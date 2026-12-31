from django.conf import settings
from django.db.models import QuerySet
from haystack.inputs import AutoQuery
from haystack.query import SearchQuerySet

from ajapaik.ajapaik.models import Album
from ajapaik.ajapaik.types import AlbumListQuery, AlbumPage
from ajapaik.ajapaik.utils import get_pagination_parameters

# Album list type filters, as (people, collections, film) flags of the legacy album selection form.
ALBUM_LIST_TYPES = {
    "person": (True, False, False),
    "collection": (False, True, False),
    "film": (False, False, True),
}
ALBUM_MAX_PAGE_SIZE = 200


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
