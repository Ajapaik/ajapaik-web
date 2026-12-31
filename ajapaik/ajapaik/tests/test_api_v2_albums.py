import json
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from django.test import RequestFactory
from rest_framework.test import APIClient

from ajapaik.ajapaik import views as ajapaik_views
from ajapaik.ajapaik.models import Album, Photo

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
