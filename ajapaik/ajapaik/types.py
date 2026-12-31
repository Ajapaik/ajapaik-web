from dataclasses import dataclass, field
from datetime import date

from django.db.models import QuerySet

from ajapaik.ajapaik.models import Album, Photo, Profile, Video


@dataclass
class UserMini:
    id: int
    name: str


@dataclass
class PaginationParameters:
    start: int
    end: int
    page: int
    total: int
    max_page: int


@dataclass
class GalleryResults:
    my_likes_only: bool
    rephoto_album_author: UserMini | None

    photo: Photo | None
    photos: QuerySet[Photo] | None
    photos_with_comments: QuerySet[Photo] | None
    photos_with_rephotos: QuerySet[Photo] | None
    videos: QuerySet[Video] | None

    # Pages and pagination
    start: int
    end: int
    page: int
    total: int
    max_page: int

    # Debugging
    execution_time: str

    album: Album | None

    # Sort orders
    order1: str = field(default="time")
    order2: str = field(default="added")
    order3: str = field(default="")


@dataclass(frozen=True)
class GalleryQuery:
    """Gallery filters and sorting with named values, translated to the legacy gallery form fields.

    ``sort`` is a key of ``gallery_service.GALLERY_SORTS``; the enum-like strings are listed there.
    """

    q: str = ""
    album: Album | None = None
    rephotos_by: Profile | None = None
    liked_only: bool = False
    sort: str = "added"
    reverse: bool = False
    lat: float | None = None
    lon: float | None = None
    scene: str | None = None
    viewpoint_elevation: str | None = None
    orientation: str | None = None
    has_people: bool = False
    backsides_only: bool = False
    not_geotagged: bool = False
    high_quality: bool = False
    date_from: date | None = None
    date_to: date | None = None
    page: int = 1
    # None uses the default gallery page size.
    page_size: int | None = None


@dataclass(frozen=True)
class GalleryPage:
    photos: list[Photo]
    # IDs of the photos on this page that the viewer likes; None for anonymous viewers.
    liked_photo_ids: set[int] | None
    page: int
    page_size: int
    max_page: int
    total: int
    album: Album | None
    rephotos_by: UserMini | None


@dataclass(frozen=True)
class BoundingBox:
    sw_lat: float
    sw_lon: float
    ne_lat: float
    ne_lon: float


@dataclass(frozen=True)
class MapPhotoQuery:
    """Original photos located inside ``bounding_box``, filtered and sorted like the gallery.

    ``filters.page`` and ``filters.page_size`` are ignored; ``limit`` caps the number of photos.
    """

    filters: GalleryQuery
    bounding_box: BoundingBox
    limit: int


@dataclass(frozen=True)
class MapPhotos:
    photos: list[Photo]
    # IDs of the listed photos that the viewer likes; None for anonymous viewers.
    liked_photo_ids: set[int] | None
    limit: int
    # All matching photos in the bounding box, also those beyond ``limit``.
    total: int


@dataclass(frozen=True)
class AlbumListQuery:
    """Front page album list filters. ``album_type`` is a key of ``album_service.ALBUM_LIST_TYPES`` or None for all."""

    q: str = ""
    album_type: str | None = None
    page: int = 1
    # None uses the default album page size.
    page_size: int | None = None


@dataclass(frozen=True)
class AlbumPage:
    albums: list[Album]
    page: int
    page_size: int
    max_page: int
    total: int
