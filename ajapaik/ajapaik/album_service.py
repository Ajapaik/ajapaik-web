from collections.abc import Sequence
from dataclasses import dataclass

from django.conf import settings
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone
from haystack.inputs import AutoQuery
from haystack.query import SearchQuerySet

from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo, Points, Profile
from ajapaik.ajapaik.stats_sql import AlbumStats
from ajapaik.ajapaik.types import AlbumListQuery, AlbumPage
from ajapaik.ajapaik.utils import get_pagination_parameters

# Album list type filters, as (people, collections, film) flags of the legacy album selection form.
ALBUM_LIST_TYPES = {
    "person": (True, False, False),
    "collection": (False, True, False),
    "film": (False, False, True),
}
ALBUM_MAX_PAGE_SIZE = 200
RECURATION_POINTS = 30
# Album types with a detail page, as in the legacy album info modal.
ALBUM_DETAIL_TYPES = (Album.CURATED, Album.COLLECTION, Album.PERSON)
NEARBY_ALBUM_DISTANCE_METRES = 5000
NEARBY_ALBUM_COUNT = 3


def get_frontpage_albums(q: str = "", people: bool = False, collections: bool = False, film: bool = False) -> QuerySet[Album]:
    """Albums listed on the front page, unordered. Without type flags, public albums with a cover except auto and favorites albums."""
    albums = Album.objects.all()
    if people:
        albums = albums.filter(cover_photo__isnull=False, atype=Album.PERSON, is_public=True)
    if collections:
        albums = albums.filter(atype=Album.COLLECTION, cover_photo__isnull=False, is_public=True)
    if film:
        albums = albums.filter(is_film_still_album=True, cover_photo__isnull=False, is_public=True)
    if not (people or collections or film):
        albums = albums.exclude(atype__in=[Album.AUTO, Album.FAVORITES]).filter(
            cover_photo__isnull=False, is_public=True
        )
    if q:
        sqs = SearchQuerySet().models(Album).filter(content=AutoQuery(q))
        albums = albums.filter(pk__in=[r.pk for r in sqs])
    return albums


def get_album_page(query: AlbumListQuery) -> AlbumPage:
    """A page of front page albums, newest first."""
    people, collections, film = ALBUM_LIST_TYPES.get(query.album_type, (False, False, False))
    albums = get_frontpage_albums(query.q, people=people, collections=collections, film=film)
    page_size = query.page_size or settings.FRONTPAGE_DEFAULT_ALBUM_PAGE_SIZE
    total = albums.count()
    start, end, max_page, page = get_pagination_parameters(query.page, total, page_size)
    return AlbumPage(
        albums=list(albums.select_related("cover_photo").order_by("-created")[start:end]),
        page=page,
        page_size=page_size,
        max_page=max_page,
        total=total,
    )


@dataclass(frozen=True)
class AlbumPhotoAdditions:
    albums: list[Album]
    # New album links; photos already in an album are skipped.
    added_count: int
    points: int


def add_photos_to_albums(profile: Profile, albums: Sequence[Album], photo_ids: Sequence[int]) -> AlbumPhotoAdditions:
    """Add photos to albums as re-curated, with points for each new link.

    An album without a cover gets the first of the photos. Unknown photo ids are skipped.
    Checking that the profile may add to the albums is up to the caller.
    """
    photos_by_id = Photo.objects.in_bulk(photo_ids)
    photos = [photos_by_id[photo_id] for photo_id in dict.fromkeys(photo_ids) if photo_id in photos_by_id]
    album_photos = []
    points = []
    with transaction.atomic():
        for album in albums:
            linked_ids = set(
                AlbumPhoto.objects.filter(album=album, photo_id__in=photos_by_id).values_list("photo_id", flat=True)
            )
            for photo in photos:
                if photo.id in linked_ids:
                    continue
                album_photos.append(AlbumPhoto(photo=photo, album=album, profile=profile, type=AlbumPhoto.RECURATED))
                points.append(
                    Points(
                        user=profile,
                        action=Points.PHOTO_RECURATION,
                        photo=photo,
                        points=RECURATION_POINTS,
                        album=album,
                        created=timezone.now(),
                    )
                )
            if album.cover_photo_id is None and photos:
                album.cover_photo = photos[0]
        AlbumPhoto.objects.bulk_create(album_photos)
        Points.objects.bulk_create(points)
        for album in albums:
            album.set_calculated_fields()
            album.light_save()
        profile.set_calculated_fields()
        profile.save()
    return AlbumPhotoAdditions(
        albums=list(albums), added_count=len(album_photos), points=RECURATION_POINTS * len(points)
    )


@dataclass(frozen=True)
class AlbumViewerStats:
    """The viewer's contributions to the album, including curated and person subalbums."""

    geotagged_photo_count: int
    rephoto_count: int
    rephotographed_photo_count: int


@dataclass(frozen=True)
class AlbumDetail:
    album: Album
    # Users who added photos, most photos first; empty for albums curated by Ajapaik.
    curators: list[Profile]
    geotagger_count: int
    rephotographer_count: int
    rephotographed_photo_count: int
    # Up to three random public curated albums within 5 km.
    nearby_albums: list[Album]
    viewer: AlbumViewerStats | None


def visible_albums(profile: Profile | None) -> Q:
    """Albums the viewer may see: public albums and their own; staff and superusers see all.

    ``profile`` is the registered viewer, or None for anonymous visitors.
    """
    if profile is None:
        return Q(is_public=True)
    if profile.user.is_staff or profile.user.is_superuser:
        return Q()
    return Q(is_public=True) | Q(profile=profile)


def get_album_detail(album_id: int, profile: Profile | None) -> AlbumDetail | None:
    """The album info of the legacy album info modal, if the viewer may see the album.

    ``profile`` is the registered viewer, or None for anonymous visitors.
    """
    album = (
        Album.objects.filter(visible_albums(profile), pk=album_id, atype__in=ALBUM_DETAIL_TYPES)
        .select_related("cover_photo")
        .first()
    )
    if album is None:
        return None
    album_ids = [
        album.id,
        *album.subalbums.filter(atype__in=[Album.CURATED, Album.PERSON]).values_list("id", flat=True),
    ]
    user_id = profile.pk if profile is not None else None
    rephoto_stats = AlbumStats.get_rephoto_stats_sql(album_ids, user_id)
    nearby_albums = []
    if album.lat and album.lon:
        nearby_albums = list(
            Album.objects.filter(
                geography__dwithin=(Point(x=album.lon, y=album.lat, srid=4326), D(m=NEARBY_ALBUM_DISTANCE_METRES)),
                is_public=True,
                atype=Album.CURATED,
            )
            .exclude(pk=album.id)
            .order_by("?")[:NEARBY_ALBUM_COUNT]
        )
    viewer = None
    if profile is not None:
        viewer = AlbumViewerStats(
            geotagged_photo_count=AlbumStats.get_user_geotagged_photo_count_sql(album_ids, user_id),
            rephoto_count=rephoto_stats["user_rephoto_count"],
            rephotographed_photo_count=rephoto_stats["user_rephotographed_photo_count"],
        )
    return AlbumDetail(
        album=album,
        curators=list(AlbumStats.get_album_curators_sql([album.id])),
        geotagger_count=AlbumStats.get_geotagging_user_count_sql(album_ids),
        rephotographer_count=rephoto_stats["rephoto_user_count"],
        rephotographed_photo_count=rephoto_stats["rephotographed_photo_count"],
        nearby_albums=nearby_albums,
        viewer=viewer,
    )

