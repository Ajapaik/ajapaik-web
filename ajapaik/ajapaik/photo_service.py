from dataclasses import dataclass

from django.db import transaction
from django.db.models import Q, QuerySet, Sum

from ajapaik.ajapaik.models import Album, GeoTag, Photo, PhotoLike, Profile
from ajapaik.ajapaik_face_recognition.models import FaceRecognitionRectangle

# Albums a photo is shown in; other types are internal (auto imports, favourites, people).
PHOTO_DETAIL_ALBUM_TYPES = (Album.CURATED, Album.COLLECTION)

LIKE_LEVEL = 1
LOVE_LEVEL = 2


@dataclass(frozen=True)
class PhotoViewerState:
    """How the current user has interacted with a photo."""

    liked: bool
    loved: bool
    has_geotagged: bool
    # In the session's photo selection; set by the view, as the selection is kept in the session.
    selected: bool = False


@dataclass(frozen=True)
class PhotoDetail:
    photo: Photo
    albums: list[Album]
    people: list[Album]
    reverse_side: Photo | None
    viewer: PhotoViewerState | None


def _get_people(photo: Photo) -> list[Album]:
    """People recognised on the photo; the consensus wins over the AI suggestion, as on the legacy page."""
    rectangles = (
        FaceRecognitionRectangle.objects.filter(photo=photo, deleted__isnull=True)
        .filter(Q(subject_consensus__isnull=False) | Q(subject_ai_suggestion__isnull=False))
        .select_related("subject_consensus", "subject_ai_suggestion")
    )
    people = {
        person.id: person
        for person in (
            rectangle.subject_consensus or rectangle.subject_ai_suggestion for rectangle in rectangles
        )
    }
    return sorted(people.values(), key=lambda person: (person.name, person.id))


def _get_viewer_state(photo: Photo, profile: Profile) -> PhotoViewerState:
    like_levels = set(
        PhotoLike.objects.filter(photo=photo, profile=profile).values_list("level", flat=True)
    )
    return PhotoViewerState(
        liked=LIKE_LEVEL in like_levels,
        loved=LOVE_LEVEL in like_levels,
        has_geotagged=GeoTag.objects.filter(photo=photo, user=profile).exists(),
    )


def _update_photo_like_stats(photo: Photo) -> None:
    likes = PhotoLike.objects.filter(photo=photo)
    photo.like_count = likes.aggregate(level_sum=Sum("level"))["level_sum"] or 0
    photo.first_like = likes.order_by("created").values_list("created", flat=True).first()
    photo.latest_like = likes.order_by("-created").values_list("created", flat=True).first()
    photo.light_save(update_fields=["like_count", "first_like", "latest_like"])


@dataclass(frozen=True)
class PhotoLikeState:
    liked: bool
    loved: bool
    like_count: int


def set_photo_like(profile: Profile, photo: Photo, level: int) -> PhotoLikeState:
    """Set how much ``profile`` likes ``photo``: 0 removes the like, ``LIKE_LEVEL`` or ``LOVE_LEVEL`` sets it.

    ``photo.like_count`` is the sum of all like levels, so a love counts twice.
    """
    with transaction.atomic():
        likes = PhotoLike.objects.select_for_update().filter(photo=photo, profile=profile)
        if level == 0:
            likes.delete()
        elif not likes.update(level=level):
            PhotoLike.objects.create(photo=photo, profile=profile, level=level)
        _update_photo_like_stats(photo)
    return PhotoLikeState(liked=level == LIKE_LEVEL, loved=level == LOVE_LEVEL, like_count=photo.like_count)


def get_photo_liker_count(photo: Photo) -> int:
    """Number of users who like or love ``photo``."""
    return PhotoLike.objects.filter(photo=photo).distinct("profile").count()


def get_photo_detail(photo_id: int, profile: Profile | None) -> PhotoDetail | None:
    """Everything the photo view shows about an original (non-rephoto) photo, or None if not found.

    Read-only: unlike the legacy photo page, this does not count a view.
    """
    photo = (
        Photo.objects.filter(pk=photo_id, rephoto_of__isnull=True)
        .select_related("source", "licence", "user", "back_of", "front_of", "video")
        .first()
    )
    if photo is None:
        return None
    albums = list(
        Album.objects.filter(photos=photo, atype__in=PHOTO_DETAIL_ALBUM_TYPES, is_public=True)
        .distinct()
        .order_by("name", "id")
    )
    reverse_side = photo.back_of or photo.front_of
    return PhotoDetail(
        photo=photo,
        albums=albums,
        people=_get_people(photo),
        reverse_side=reverse_side if reverse_side and not reverse_side.soft_deleted else None,
        viewer=_get_viewer_state(photo, profile) if profile is not None else None,
    )


def get_photo_rephotos(photo_id: int) -> QuerySet[Photo] | None:
    """Rephotos of an original photo, oldest first, or None if the photo does not exist."""
    if not Photo.objects.filter(pk=photo_id, rephoto_of__isnull=True).exists():
        return None
    return (
        Photo.objects.filter(rephoto_of_id=photo_id)
        .select_related("user", "licence")
        .order_by("created", "id")
    )
