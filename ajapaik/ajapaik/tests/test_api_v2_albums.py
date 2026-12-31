import json
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth.models import User
from django.contrib.gis.geos import Point
from django.test import RequestFactory
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik import views as ajapaik_views
from ajapaik.ajapaik.models import Album, AlbumPhoto, GeoTag, Photo

ALBUMS_URL = "/api/v2/albums/"


def _make_photo(**fields: Any) -> Photo:
    photo = Photo(**fields)
    photo.light_save()
    return photo


def _make_album(name: str, atype: int, **fields: Any) -> Album:
    album = Album(name=name, atype=atype, **fields)
    album.light_save()
    return album


def _search_results(*albums: Album) -> MagicMock:
    search = MagicMock()
    search.return_value.models.return_value.filter.return_value = [MagicMock(pk=album.pk) for album in albums]
    return search


@pytest.fixture
def albums() -> dict[str, Album]:
    cover = _make_photo(description="Cover", width=800, height=400)
    return {
        "curated": _make_album(
            "Tartu",
            Album.CURATED,
            cover_photo=cover,
            cover_photo_flipped=True,
            photo_count_with_subalbums=10,
            geotagged_photo_count_with_subalbums=4,
            rephoto_count_with_subalbums=2,
            comments_count_with_subalbums=1,
        ),
        "collection": _make_album("ERM", Album.COLLECTION, cover_photo=cover),
        "film": _make_album("Film", Album.CURATED, cover_photo=cover, is_film_still_album=True),
        "person": _make_album("Person", Album.PERSON, cover_photo=cover),
        "private_person": _make_album("Private person", Album.PERSON, cover_photo=cover, is_public=False),
        "without_cover": _make_album("No cover", Album.CURATED),
        "private": _make_album("Private", Album.CURATED, cover_photo=cover, is_public=False),
        "auto": _make_album("Auto", Album.AUTO, cover_photo=cover),
        "favorites": _make_album("Favorites", Album.FAVORITES, cover_photo=cover),
    }


def _legacy_albums(**params: Any) -> dict[str, Any]:
    request = RequestFactory().get("/frontpage-async-albums/", params)
    return json.loads(ajapaik_views.frontpage_async_albums(request).content)


@pytest.mark.django_db
def test_legacy_frontpage_albums_filters_and_paginates(albums: dict[str, Album]) -> None:
    default = _legacy_albums()

    assert {key: default[key] for key in ("start", "end", "total", "max_page", "page")} == {
        "start": 0,
        "end": 4,
        "total": 4,
        "max_page": 1,
        "page": 1,
    }
    assert [album["id"] for album in default["albums"]] == [
        albums["person"].id,
        albums["film"].id,
        albums["collection"].id,
        albums["curated"].id,
    ]
    assert default["albums"][3] == {
        "id": albums["curated"].id,
        "name": "Tartu",
        "cover_photo_height": 200,
        "cover_photo_width": 400,
        "cover_photo_flipped": True,
        "photo_count_with_subalbums": 10,
        "cover_photo": albums["curated"].cover_photo_id,
        "geotagged_photo_count_with_subalbums": 4,
        "comments_count_with_subalbums": 1,
        "rephoto_count_with_subalbums": 2,
        "is_film_still_album": False,
        "album_type": "Curated",
    }
    assert [album["id"] for album in _legacy_albums(people="on")["albums"]] == [albums["person"].id]
    assert [album["id"] for album in _legacy_albums(collections="on")["albums"]] == [albums["collection"].id]
    assert [album["id"] for album in _legacy_albums(film="on")["albums"]] == [albums["film"].id]
    with patch("ajapaik.ajapaik.album_service.SearchQuerySet", _search_results(albums["curated"], albums["private"])):
        assert [album["id"] for album in _legacy_albums(q="tartu")["albums"]] == [albums["curated"].id]
    with patch("ajapaik.ajapaik.album_service.SearchQuerySet", _search_results()):
        empty = _legacy_albums(q="nothing")
    assert {key: empty[key] for key in ("start", "end", "total", "max_page", "page", "albums")} == {
        "start": 0,
        "end": 0,
        "total": 0,
        "max_page": 0,
        "page": 1,
        "albums": [],
    }


@pytest.mark.django_db
def test_v2_albums_lists_front_page_albums_newest_first(albums: dict[str, Album]) -> None:
    response = APIClient().get(ALBUMS_URL)

    assert response.status_code == 200
    body = response.json()
    assert body["pagination"] == {"page": 1, "page_size": 50, "max_page": 1, "total": 4}
    assert [album["id"] for album in body["results"]] == [
        albums["person"].id,
        albums["film"].id,
        albums["collection"].id,
        albums["curated"].id,
    ]
    cover = albums["curated"].cover_photo
    assert body["results"][3] == {
        "id": albums["curated"].id,
        "name": "Tartu",
        "type": "curated",
        "film_stills": False,
        "cover": {
            "photo_id": cover.id,
            "media": {
                "iiif_service_url": f"/iiif/3/{cover.id}",
                "version": body["results"][3]["cover"]["media"]["version"],
                "width": 800,
                "height": 400,
                "aspect_ratio": 2.0,
            },
        },
        "stats": {"photos": 10, "geotagged_photos": 4, "rephotos": 2, "comments": 1},
    }
    assert (body["results"][1]["type"], body["results"][1]["film_stills"]) == ("curated", True)


@pytest.mark.django_db
def test_v2_albums_filters_by_type_search_and_page(albums: dict[str, Album]) -> None:
    client = APIClient()

    def ids(**params: Any) -> list[int]:
        return [album["id"] for album in client.get(ALBUMS_URL, params).json()["results"]]

    assert ids(type="person") == [albums["person"].id]
    assert ids(type="collection") == [albums["collection"].id]
    assert ids(type="film") == [albums["film"].id]
    second_page = client.get(ALBUMS_URL, {"page": 2, "page_size": 3}).json()
    assert [album["id"] for album in second_page["results"]] == [albums["curated"].id]
    assert second_page["pagination"] == {"page": 2, "page_size": 3, "max_page": 2, "total": 4}
    with patch("ajapaik.ajapaik.album_service.SearchQuerySet", _search_results(albums["curated"], albums["private"])):
        assert ids(q="tartu") == [albums["curated"].id]
    with patch("ajapaik.ajapaik.album_service.SearchQuerySet", _search_results()):
        empty = client.get(ALBUMS_URL, {"q": "nothing"}).json()
    assert empty == {"results": [], "pagination": {"page": 1, "page_size": 50, "max_page": 0, "total": 0}}
    invalid = client.get(ALBUMS_URL, {"type": "auto", "page_size": 201, "page": 0})
    assert (invalid.status_code, set(invalid.json())) == (400, {"type", "page_size", "page"})


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


@pytest.mark.django_db
def test_v2_album_detail_shows_info_stats_curators_and_viewer_contributions() -> None:
    curator, viewer, other = _make_user("album_curator"), _make_user("album_viewer"), _make_user("album_other")
    album = _make_album(
        "Tartu", Album.CURATED, description="Old town", lat=58.38, lon=26.72,
        geography=Point(26.72, 58.38, srid=4326), photo_count_with_subalbums=2, similar_photo_count_with_subalbums=1,
    )
    subalbum = _make_album("Tartu streets", Album.CURATED, subalbum_of=album)
    nearby = _make_album("Emajogi", Album.CURATED, lat=58.381, lon=26.73, geography=Point(26.73, 58.381, srid=4326))
    _make_album("Hidden", Album.CURATED, is_public=False, lat=58.38, lon=26.72, geography=Point(26.72, 58.38, srid=4326))
    hall, street = _make_photo(description="Hall"), _make_photo(description="Street")
    AlbumPhoto.objects.create(album=album, photo=hall, profile=curator.profile, type=AlbumPhoto.CURATED)
    AlbumPhoto.objects.create(album=subalbum, photo=street, profile=curator.profile, type=AlbumPhoto.CURATED)
    for user, photo in ((viewer, hall), (other, hall), (other, street)):
        GeoTag.objects.create(photo=photo, user=user.profile, lat=58.38, lon=26.72, trustworthiness=0.5)
    _make_photo(rephoto_of=hall, user=viewer.profile)
    _make_photo(rephoto_of=street, user=other.profile)
    client = APIClient()
    client.force_login(viewer)

    data = client.get(f"{ALBUMS_URL}{album.id}/").json()

    assert {key: data[key] for key in ("id", "name", "description", "type", "location")} == {
        "id": album.id, "name": "Tartu", "description": "Old town", "type": "curated",
        "location": {"lat": 58.38, "lon": 26.72},
    }
    assert [curator_link["id"] for curator_link in data["curators"]] == [curator.id]
    assert data["stats"] == {
        "photos": 2, "geotagged_photos": 0, "rephotos": 0, "comments": 0, "geotaggers": 2,
        "rephotographers": 2, "rephotographed_photos": 2, "similar_photos": 1, "confirmed_similar_photos": 0,
    }
    assert data["nearby_albums"] == [{"id": nearby.id, "name": "Emajogi"}]
    assert data["viewer"] == {"geotagged_photos": 1, "rephotos": 1, "rephotographed_photos": 1}

    anonymous = APIClient().get(f"{ALBUMS_URL}{album.id}/").json()
    assert anonymous["viewer"] is None
    assert anonymous["stats"]["rephotographers"] == 2


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("viewer", "can_see"),
    [("owner", True), ("staff", True), ("superuser", True), ("other", False), ("anonymous", False)],
)
def test_v2_private_albums_are_shown_only_to_their_owner_and_staff(viewer: str, can_see: bool) -> None:
    owner = _make_user("private_album_owner")
    album = _make_album("Family", Album.CURATED, is_public=False, profile=owner.profile)
    photo = _make_photo(description="Grandma", lat=58.38, lon=26.72)
    AlbumPhoto.objects.create(album=album, photo=photo, profile=owner.profile, type=AlbumPhoto.CURATED)
    users = {
        "owner": owner,
        "staff": User.objects.create_user("album_staff", "staff@example.com", get_random_string(16), is_staff=True),
        "superuser": User.objects.create_superuser("album_admin", "admin@example.com", get_random_string(16)),
        "other": _make_user("private_album_other"),
    }
    client = APIClient()
    if viewer in users:
        client.force_login(users[viewer])
    area = {"sw_lat": 58.3, "sw_lon": 26.6, "ne_lat": 58.4, "ne_lon": 26.8}

    detail = client.get(f"{ALBUMS_URL}{album.id}/")
    gallery = client.get("/api/v2/photos/", {"album": album.id})
    photo_map = client.get("/api/v2/map/photos/", {**area, "album": album.id})

    if can_see:
        assert detail.status_code == 200
        assert [result["id"] for result in gallery.json()["results"]] == [photo.id]
        assert [result["id"] for result in photo_map.json()["results"]] == [photo.id]
    else:
        assert detail.status_code == 404
        unknown_album = client.get("/api/v2/photos/", {"album": 999999}).json()["album"]
        for response in (gallery, photo_map):
            assert response.status_code == 400
            assert response.json()["album"] == [unknown_album[0].replace("999999", str(album.id))]


@pytest.mark.django_db
def test_v2_album_detail_is_only_for_curated_collection_and_person_albums() -> None:
    auto_album = _make_album("Import", Album.AUTO)
    person = _make_album("Jaan Tonisson", Album.PERSON)

    assert APIClient().get(f"{ALBUMS_URL}{auto_album.id}/").status_code == 404
    assert APIClient().get(f"{ALBUMS_URL}999999/").status_code == 404
    response = APIClient().get(f"{ALBUMS_URL}{person.id}/")
    assert response.status_code == 200
    assert response.json()["location"] is None
    assert response.json()["curators"] == []

