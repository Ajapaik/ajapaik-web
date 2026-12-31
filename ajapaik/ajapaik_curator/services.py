import json
import logging
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from django.contrib.gis.geos import Point
from django.db.models import Count, Q, QuerySet
from haystack import connections

from ajapaik.ajapaik.models import Album, Profile
from ajapaik.ajapaik.utils import _join_2_json_objects
from ajapaik.ajapaik_curator.curator_drivers.europeana import EuropeanaDriver
from ajapaik.ajapaik_curator.curator_drivers.finna import FinnaDriver
from ajapaik.ajapaik_curator.curator_drivers.flickr_commons import FlickrCommonsDriver
from ajapaik.ajapaik_curator.curator_drivers.fotis import FotisDriver
from ajapaik.ajapaik_curator.curator_drivers.valimimoodul import ValimimoodulDriver
from ajapaik.ajapaik_curator.curator_drivers.wikimediacommons import CommonsDriver

logger = logging.getLogger(__name__)

PARENT_ALBUM_CANDIDATE_LIMIT = 50
# Album types users can create; the other types come from imports or are internal.
CREATABLE_ALBUM_TYPES = (Album.CURATED, Album.PERSON)


class AlbumNotFound(Exception):
    """The album does not exist or is not owned by the requesting profile."""


class InvalidParentAlbum(Exception):
    """The requested parent album does not exist or cannot be used as a parent."""


@dataclass(frozen=True)
class CuratorAlbumChanges:
    name: str
    description: str
    open: bool
    is_public: bool
    parent_album_id: int | None
    area_lat: float | None
    area_lng: float | None


@dataclass(frozen=True)
class CuratorAlbumUpdateResult:
    album: Album
    parent_changed: bool


@dataclass(frozen=True)
class CuratorSearchParams:
    """Which archives to search and how. Defaults are the ones the search form starts with."""

    full_search: str = ""
    use_muis: bool = False
    use_digar: bool = False
    use_mka: bool = False
    use_etera: bool = False
    use_flickr: bool = False
    use_utlib: bool = False
    use_finna: bool = False
    use_commons: bool = False
    use_europeana: bool = False
    use_fotis: bool = False
    reference_code_only: bool = False
    driver_page: int | None = 1
    filter_existing: bool = True
    ids: list[str] = field(default_factory=list)

    @classmethod
    def from_form_data(cls, cleaned_data: dict[str, Any]) -> "CuratorSearchParams":
        return cls(
            full_search=cleaned_data["fullSearch"],
            use_muis=cleaned_data["useMUIS"],
            use_digar=cleaned_data["useDIGAR"],
            use_mka=cleaned_data["useMKA"],
            use_etera=cleaned_data["useETERA"],
            use_flickr=cleaned_data["useFlickr"],
            use_utlib=cleaned_data["useUTLIB"],
            use_finna=cleaned_data["useFinna"],
            use_commons=cleaned_data["useCommons"],
            use_europeana=cleaned_data["useEuropeana"],
            use_fotis=cleaned_data["useFotis"],
            reference_code_only=cleaned_data["referenceCodeOnly"],
            driver_page=cleaned_data["driverPage"],
            filter_existing=cleaned_data["filterExisting"],
            ids=list(cleaned_data["ids"] or []),
        )

    def as_driver_query(self) -> dict[str, Any]:
        """The camelCase dictionary the curator search drivers read."""
        return {
            "fullSearch": self.full_search,
            "useMUIS": self.use_muis,
            "useDIGAR": self.use_digar,
            "useMKA": self.use_mka,
            "useETERA": self.use_etera,
            "useFlickr": self.use_flickr,
            "useUTLIB": self.use_utlib,
            "useFinna": self.use_finna,
            "useCommons": self.use_commons,
            "useEuropeana": self.use_europeana,
            "useFotis": self.use_fotis,
            "referenceCodeOnly": self.reference_code_only,
            "driverPage": self.driver_page,
            "filterExisting": self.filter_existing,
            "ids": self.ids,
        }


def album_name_translation_fields() -> list[str]:
    return [
        field.name
        for field in Album._meta.concrete_fields
        if field.name == "name" or field.name.startswith("name_")
    ]


def get_my_albums(profile: Profile) -> QuerySet[Album]:
    """Curated and person albums owned by the profile, newest first."""
    return (
        Album.objects.filter(profile=profile, atype__in=[Album.CURATED, Album.PERSON])
        .only("id", "photo_count_with_subalbums", *album_name_translation_fields())
        .order_by("-created")
    )


def get_my_album(profile: Profile, album_id: int) -> Album:
    """An album owned by ``profile``, with its parent album loaded. Raises ``AlbumNotFound``."""
    try:
        return Album.objects.select_related("subalbum_of").get(pk=album_id, profile=profile)
    except Album.DoesNotExist as exc:
        raise AlbumNotFound from exc


def get_my_imports(profile: Profile) -> QuerySet[Album]:
    """Albums created automatically for the profile's curator imports, newest first.

    Each album is annotated with ``photo_count_annotated``.
    """
    return (
        Album.objects.filter(profile=profile, atype=Album.AUTO)
        .annotate(photo_count_annotated=Count("albumphoto"))
        .only("id", "created", *album_name_translation_fields())
        .order_by("-created")
    )


def get_selectable_albums(profile: Profile) -> QuerySet[Album]:
    """Albums the profile may add curated photos to, ordered by name."""
    return Album.objects.filter(
        ((Q(profile=profile) | Q(is_public=True)) & ~Q(atype=Album.AUTO))
        | (Q(open=True) & ~Q(atype=Album.AUTO))
    ).order_by("name")


def _name_contains(query: str) -> Q:
    condition = Q()
    for name_field in album_name_translation_fields():
        if name_field != "name_original_language":
            condition |= Q(**{f"{name_field}__icontains": query})
    return condition


def get_parent_album_candidates(
    profile: Profile, query: str | None = None, exclude: Iterable[Any] = ()
) -> QuerySet[Album]:
    """Top-level albums the profile may use as a parent album, newest first, at most 50."""
    albums = Album.objects.filter(
        Q(profile=profile, subalbum_of__isnull=True, is_public=True)
        | Q(open=True, subalbum_of__isnull=True)
    ).order_by("-created")
    exclude = list(exclude)
    if exclude:
        albums = albums.exclude(pk__in=exclude)
    if query:
        albums = albums.filter(_name_contains(query))
    return albums[:PARENT_ALBUM_CANDIDATE_LIMIT]


def run_curator_search(params: CuratorSearchParams) -> str:
    """Search the selected archives and return the combined result as a JSON string."""
    query = params.as_driver_query()
    response = json.dumps({})

    if params.use_muis or params.use_mka or params.use_digar or params.use_etera or params.use_utlib:
        valimimoodul_driver = ValimimoodulDriver()
        if params.ids:
            response = valimimoodul_driver.transform_response(
                valimimoodul_driver.get_by_ids(params.ids), params.filter_existing
            )
    else:
        valimimoodul_driver = None

    if not params.full_search:
        return response

    if valimimoodul_driver and not params.ids:
        response = _join_2_json_objects(
            response,
            valimimoodul_driver.transform_response(
                valimimoodul_driver.search(query), params.filter_existing
            ),
        )

    if params.use_flickr:
        flickr_driver = FlickrCommonsDriver()
        response = _join_2_json_objects(
            response,
            flickr_driver.transform_response(flickr_driver.search(query), params.filter_existing),
        )

    if params.use_commons:
        commons_driver = CommonsDriver()
        response = _join_2_json_objects(
            response,
            commons_driver.transform_response(commons_driver.search(query), params.filter_existing),
        )

    if params.use_europeana:
        europeana_driver = EuropeanaDriver()
        response = _join_2_json_objects(
            response,
            europeana_driver.transform_response(
                europeana_driver.search(query), params.filter_existing
            ),
        )

    if params.use_finna:
        finna_driver = FinnaDriver()
        response = _join_2_json_objects(
            response,
            finna_driver.transform_response(
                finna_driver.search(query), params.filter_existing, params.driver_page
            ),
        )

    if params.use_fotis:
        fotis_driver = FotisDriver()
        response = _join_2_json_objects(
            response,
            fotis_driver.transform_response(fotis_driver.search(query), params.filter_existing),
        )

    return response

def sync_parent_album_counts(old_parent: Album | None, new_parent: Album | None) -> None:
    for parent in (old_parent, new_parent):
        if parent is not None:
            parent.set_calculated_fields()
            parent.light_save()


def update_album_search_index(album: Album) -> None:
    try:
        connections["default"].get_unified_index().get_index(Album).update_object(album)
    except Exception:
        logger.warning(
            "Failed to update Haystack search index for album %s",
            album.id,
            exc_info=True,
        )


def _get_parent_album(profile: Profile, parent_album_id: int | None, album: Album | None = None) -> Album | None:
    """The profile's own public album or an open album; raises ``InvalidParentAlbum``."""
    if not parent_album_id:
        return None
    candidates = Album.objects.filter(
        Q(profile=profile, is_public=True, pk=parent_album_id) | Q(open=True, pk=parent_album_id)
    )
    if album is not None:
        candidates = candidates.exclude(id=album.id)
    try:
        return candidates.get()
    except Album.DoesNotExist as exc:
        raise InvalidParentAlbum from exc


def create_curator_album(profile: Profile, atype: int, changes: CuratorAlbumChanges) -> Album:
    """A new curated or person album owned by ``profile``; raises ``InvalidParentAlbum``."""
    if atype not in CREATABLE_ALBUM_TYPES:
        raise ValueError(f"Users cannot create albums of type {atype}")
    album = Album(
        profile=profile,
        atype=atype,
        name=changes.name,
        description=changes.description,
        open=changes.open,
        is_public=changes.is_public,
        subalbum_of=_get_parent_album(profile, changes.parent_album_id),
    )
    if changes.area_lat is not None and changes.area_lng is not None:
        album.lat = changes.area_lat
        album.lon = changes.area_lng
    # A full save sets the geography, updates the parent album's counts and the search index.
    album.save()
    return album


def update_curator_album(
    profile: Profile, album_id: int, changes: CuratorAlbumChanges
) -> CuratorAlbumUpdateResult:
    """Replace the editable fields of an album owned by ``profile``.

    Raises ``AlbumNotFound`` or ``InvalidParentAlbum``; nothing is saved in that case.
    """
    album = get_my_album(profile, album_id)

    old_parent = album.subalbum_of
    name_fields = album_name_translation_fields()
    before_names = {field: getattr(album, field) for field in name_fields}

    album.name = changes.name
    album.description = changes.description
    album.open = changes.open
    album.is_public = changes.is_public

    changed_name_fields = [
        field for field in name_fields if getattr(album, field) != before_names[field]
    ]
    fields_to_update = list(
        dict.fromkeys(["name", *changed_name_fields, "description", "open", "is_public"])
    )

    if changes.area_lat is not None and changes.area_lng is not None:
        album.lat = changes.area_lat
        album.lon = changes.area_lng
        album.geography = Point(x=float(album.lon), y=float(album.lat), srid=4326)
        fields_to_update.extend(["lat", "lon", "geography"])

    album.subalbum_of = _get_parent_album(profile, changes.parent_album_id, album)
    fields_to_update.append("subalbum_of")

    # update_fields avoids the expensive set_calculated_fields() and recursive parent saves
    album.save(update_fields=fields_to_update)

    parent_changed = (old_parent.id if old_parent else None) != album.subalbum_of_id
    if parent_changed:
        sync_parent_album_counts(old_parent, album.subalbum_of)

    update_album_search_index(album)

    return CuratorAlbumUpdateResult(album=album, parent_changed=parent_changed)
