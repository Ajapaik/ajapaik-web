import datetime
import json
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.contrib.gis.geos import Point
from django.db import connection
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik import views as ajapaik_views
from ajapaik.ajapaik.gallery_service import _legacy_gallery_form_data, get_filtered_data_for_gallery
from ajapaik.ajapaik.models import Album, AlbumPhoto, GeoTag, Licence, Photo, PhotoLike, Source
from ajapaik.ajapaik.types import GalleryQuery
from ajapaik.ajapaik_face_recognition.models import FaceRecognitionRectangle


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo(**fields: Any) -> Photo:
    photo = Photo(**fields)
    photo.light_save()
    return photo


def _make_album(name: str, atype: int, **fields: Any) -> Album:
    album = Album(name=name, atype=atype, **fields)
    album.light_save()
    return album


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_login(user)
    return client


def _photo_url(photo: Photo) -> str:
    return f"/api/v2/photos/{photo.id}/"


@pytest.mark.django_db
def test_v2_photo_detail_groups_photo_fields_into_work_item_and_media() -> None:
    uploader = _make_user("v2_photo_uploader")
    source = Source.objects.create(name="ERM", description="Estonian National Museum")
    licence = Licence.objects.create(name="CC BY 4.0", url="https://creativecommons.org/licenses/by/4.0/")
    photo = _make_photo(
        title="Town hall square",
        description="Market day",
        author="J. Riet",
        date=timezone.make_aware(datetime.datetime(1938, 6, 1)),
        date_text="1938",
        lat=58.38,
        lon=26.72,
        azimuth=0,
        scene=Photo.EXTERIOR,
        source=source,
        source_key="ERM Fk 123",
        source_url="https://www.muis.ee/museaalview/1",
        licence=licence,
        muis_title="Raekoja plats",
        user=uploader.profile,
        width=2000,
        height=1500,
        rotated=90,
        geotag_count=4,
    )
    back = _make_photo(description="Back side", front_of=photo)
    photo.back_of = back
    photo.light_save()
    rephoto = _make_photo(rephoto_of=photo)
    curated = _make_album("Tartu", Album.CURATED)
    private = _make_album("Private", Album.CURATED, is_public=False)
    auto = _make_album("Import", Album.AUTO)
    person = _make_album("Jaan Tõnisson", Album.PERSON)
    for album in (curated, private, auto):
        AlbumPhoto.objects.create(album=album, photo=photo)
    FaceRecognitionRectangle.objects.create(photo=photo, subject_consensus=person, coordinates="[1, 2, 3, 4]")
    FaceRecognitionRectangle.objects.create(
        photo=photo, subject_ai_suggestion=person, coordinates="[5, 6, 7, 8]"
    )

    response = APIClient().get(_photo_url(photo))

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == photo.id
    assert data["canonical_url"] == photo.absolute_url
    assert data["work"] == {
        "title": "Town hall square",
        "display_text": "Town hall square",
        "description": "Market day",
        "description_original_language": None,
        "author": {"name": "J. Riet", "is_uploader": False},
        "dating": {"text": "1938", "date": "1938-06-01"},
        "location": {
            "lat": 58.38,
            "lon": 26.72,
            "azimuth": 0.0,
            "address": None,
            "confidence": 0.0,
            "azimuth_confidence": 0.0,
        },
        "scene": "exterior",
        "viewpoint_elevation": None,
        "keywords": None,
        "people": [{"id": person.id, "name": "Jaan Tõnisson"}],
    }
    assert data["item"]["source"] == {"id": source.id, "name": "ERM", "description": "Estonian National Museum"}
    assert data["item"]["source_key"] == "ERM Fk 123"
    assert data["item"]["licence"]["name"] == "CC BY 4.0"
    assert data["item"]["source_texts"]["title"] == "Raekoja plats"
    assert data["item"]["reverse_side"] == {"id": back.id, "canonical_url": back.absolute_url}
    assert data["item"]["video"] is None
    assert data["media"] == {
        "iiif_service_url": f"/iiif/3/{photo.id}",
        "version": "f0i0r90",
        "width": 2000,
        "height": 1500,
        "aspect_ratio": pytest.approx(4 / 3),
    }
    assert data["uploader"]["id"] == uploader.id
    assert data["albums"] == [{"id": curated.id, "name": "Tartu", "type": "curated"}]
    assert data["stats"]["geotag_count"] == 4
    assert data["viewer"] is None
    assert APIClient().get(_photo_url(rephoto)).status_code == 404
    assert APIClient().get(f"/api/v2/photos/{photo.id + 1000}/").status_code == 404


@pytest.mark.django_db
def test_v2_photo_detail_reports_the_viewers_likes_and_geotags() -> None:
    viewer = _make_user("v2_photo_viewer")
    photo = _make_photo(description="Liked")
    PhotoLike.objects.create(photo=photo, profile=viewer.profile, level=2)
    GeoTag.objects.create(
        photo=photo, user=viewer.profile, lat=58.0, lon=26.0, type=GeoTag.MAP, trustworthiness=0.5
    )
    client = _client_for(viewer)

    with CaptureQueriesContext(connection) as queries:
        data = client.get(_photo_url(photo)).json()

    assert data["viewer"] == {"liked": False, "loved": True, "has_geotagged": True, "selected": False}
    assert data["work"]["title"] is None
    assert data["work"]["display_text"] == "Liked"
    assert data["item"]["source"] is None
    assert data["media"]["aspect_ratio"] is None
    assert len(queries) < 15


@pytest.mark.django_db
def test_v2_photo_rephotos_are_paginated_oldest_first() -> None:
    rephotographer = _make_user("v2_rephotographer")
    photo = _make_photo(description="Original", width=400, height=300)
    first = _make_photo(rephoto_of=photo, user=rephotographer.profile, lat=58.1, cam_yaw=0.5, width=800)
    second = _make_photo(rephoto_of=photo)

    response = APIClient().get(f"/api/v2/photos/{photo.id}/rephotos/")
    page = APIClient().get(f"/api/v2/photos/{photo.id}/rephotos/?limit=1&offset=1").json()

    assert response.status_code == 200
    data = response.json()
    assert data["count"] == 2
    assert [rephoto["id"] for rephoto in data["results"]] == [first.id, second.id]
    assert data["results"][0]["author"]["id"] == rephotographer.id
    assert data["results"][0]["camera"]["lat"] == 58.1
    assert data["results"][0]["camera"]["yaw"] == 0.5
    assert data["results"][0]["media"]["iiif_service_url"] == f"/iiif/3/{first.id}"
    assert data["results"][1]["author"] is None
    assert [rephoto["id"] for rephoto in page["results"]] == [second.id]
    assert APIClient().get(f"/api/v2/photos/{first.id}/rephotos/").status_code == 404


GALLERY_URL = "/api/v2/photos/"


def _ids(response: Any) -> list[int]:
    return [photo["id"] for photo in response.json()["results"]]


@pytest.mark.django_db
def test_v2_gallery_lists_original_photos_newest_first_with_pages(settings: Any) -> None:
    settings.FRONTPAGE_DEFAULT_PAGE_SIZE = 2
    oldest, middle, newest = (_make_photo(description=f"Photo {n}") for n in range(3))
    _make_photo(rephoto_of=oldest)

    first_page = APIClient().get(GALLERY_URL)
    second_page = APIClient().get(GALLERY_URL, {"page": 2})
    reversed_page = APIClient().get(GALLERY_URL, {"reverse": "true"})

    assert first_page.status_code == 200
    assert _ids(first_page) == [newest.id, middle.id]
    assert first_page.json()["pagination"] == {"page": 1, "page_size": 2, "max_page": 2, "total": 3}
    assert first_page.json()["album"] is None
    assert _ids(second_page) == [oldest.id]
    assert _ids(reversed_page) == [oldest.id, middle.id]
    custom_size = APIClient().get(GALLERY_URL, {"page": 2, "page_size": 1})
    assert _ids(custom_size) == [middle.id]
    assert custom_size.json()["pagination"] == {"page": 2, "page_size": 1, "max_page": 3, "total": 3}
    assert APIClient().get(GALLERY_URL, {"page_size": 201}).status_code == 400
    card = first_page.json()["results"][0]
    assert card["canonical_url"] == newest.absolute_url
    assert card["work"]["display_text"] == "Photo 2"
    assert card["media"]["iiif_service_url"] == f"/iiif/3/{newest.id}"
    assert card["viewer"] is None


@pytest.mark.django_db
def test_v2_gallery_filters_and_sorts_with_named_parameters() -> None:
    album = _make_album("Tartu", Album.CURATED)
    subalbum = _make_album("Tartu streets", Album.CURATED, subalbum_of=album)
    interior = _make_photo(description="Hall", scene=Photo.INTERIOR, comment_count=1, aspect_ratio=0.7)
    exterior = _make_photo(description="Street", scene=Photo.EXTERIOR, comment_count=5, aspect_ratio=1.5)
    elsewhere = _make_photo(description="Elsewhere", comment_count=9)
    AlbumPhoto.objects.create(album=album, photo=interior)
    AlbumPhoto.objects.create(album=subalbum, photo=exterior)

    in_album = APIClient().get(GALLERY_URL, {"album": album.id, "sort": "comment_count"})
    least_commented = APIClient().get(GALLERY_URL, {"sort": "comment_count", "reverse": "true"})

    assert _ids(in_album) == [exterior.id, interior.id]
    assert in_album.json()["album"] == {"id": album.id, "name": "Tartu"}
    assert _ids(least_commented) == [interior.id, exterior.id, elsewhere.id]
    assert _ids(APIClient().get(GALLERY_URL, {"scene": "interior"})) == [interior.id]
    assert _ids(APIClient().get(GALLERY_URL, {"orientation": "landscape"})) == [exterior.id]
    invalid = APIClient().get(GALLERY_URL, {"sort": "order1", "scene": "attic", "album": 0})
    assert invalid.status_code == 400
    assert set(invalid.json()) == {"sort", "scene", "album"}


@pytest.mark.django_db
def test_v2_gallery_sorts_by_distance_from_given_location() -> None:
    far = _make_photo(description="Tallinn", lat=59.437, lon=24.745, geography=Point(24.745, 59.437, srid=4326))
    near = _make_photo(description="Tartu", lat=58.38, lon=26.72, geography=Point(26.72, 58.38, srid=4326))
    _make_photo(description="Not geotagged")

    response = APIClient().get(GALLERY_URL, {"sort": "distance", "lat": 58.37, "lon": 26.71})

    assert _ids(response) == [near.id, far.id]


@pytest.mark.django_db
def test_v2_gallery_search_uses_the_search_index() -> None:
    match = _make_photo(description="Town hall")
    _make_photo(description="Other")

    with patch("ajapaik.ajapaik.gallery_service.SearchQuerySet") as search:
        search.return_value.models.return_value.filter.return_value.values_list.return_value = [match.id]
        response = APIClient().get(GALLERY_URL, {"q": "town"})

    assert _ids(response) == [match.id]


@pytest.mark.django_db
def test_v2_gallery_liked_only_needs_login_and_marks_liked_photos() -> None:
    viewer = _make_user("v2_gallery_viewer")
    liked = _make_photo(description="Liked")
    other = _make_photo(description="Other")
    PhotoLike.objects.create(photo=liked, profile=viewer.profile, level=1)
    client = _client_for(viewer)

    assert APIClient().get(GALLERY_URL, {"liked_only": "true"}).status_code == 401
    assert _ids(client.get(GALLERY_URL, {"liked_only": "true"})) == [liked.id]
    viewer_states = {photo["id"]: photo["viewer"] for photo in client.get(GALLERY_URL).json()["results"]}
    assert viewer_states == {other.id: {"liked": False, "selected": False}, liked.id: {"liked": True, "selected": False}}


@pytest.mark.django_db
def test_gallery_page_size_without_page_still_returns_first_photos_for_the_map() -> None:
    _make_photo(description="Old")
    newest = _make_photo(description="New")
    map_form_data = _legacy_gallery_form_data(GalleryQuery())
    del map_form_data["page"]

    results = get_filtered_data_for_gallery(None, map_form_data, page_size=1)

    assert [photo.id for photo in results.photos] == [newest.id]


MAP_URL = "/api/v2/map/photos/"
TARTU = {"sw_lat": 58.3, "sw_lon": 26.6, "ne_lat": 58.4, "ne_lon": 26.8}


@pytest.mark.django_db
def test_v2_map_lists_original_photos_inside_the_area_up_to_the_limit() -> None:
    older = _make_photo(description="Town hall", lat=58.38, lon=26.72, azimuth=90)
    newer = _make_photo(description="Bridge", lat=58.381, lon=26.73)
    _make_photo(description="Tallinn", lat=59.437, lon=24.745)
    _make_photo(description="Not geotagged")
    _make_photo(rephoto_of=older, lat=58.38, lon=26.72)

    response = APIClient().get(MAP_URL, TARTU)
    limited = APIClient().get(MAP_URL, {**TARTU, "limit": 1, "reverse": "true"})

    assert response.status_code == 200
    assert _ids(response) == [newer.id, older.id]
    assert response.json()["pagination"] == {"limit": 1000, "total": 2}
    marker = response.json()["results"][1]
    location = marker["work"]["location"]
    assert (location["lat"], location["lon"], location["azimuth"]) == (58.38, 26.72, 90.0)
    assert marker["media"]["iiif_service_url"] == f"/iiif/3/{older.id}"
    assert _ids(limited) == [older.id]
    assert limited.json()["pagination"] == {"limit": 1, "total": 2}


@pytest.mark.django_db
def test_v2_map_matches_the_legacy_map_data() -> None:
    album = _make_album("Tartu", Album.CURATED)
    in_album = _make_photo(description="Hall", lat=58.38, lon=26.72, scene=Photo.INTERIOR)
    outside_album = _make_photo(description="Street", lat=58.39, lon=26.71, scene=Photo.INTERIOR)
    _make_photo(description="Yard", lat=58.37, lon=26.70, scene=Photo.EXTERIOR)
    AlbumPhoto.objects.create(album=album, photo=in_album)
    client = _client_for(_make_user("v2_map_viewer"))

    legacy = client.post("/map-data/", {**TARTU, "interiors": "true"}).json()["photos"]
    legacy_in_album = client.post(
        "/map-data/", {**TARTU, "album": album.id, "limit_by_album": "true", "count_limit": 1}
    ).json()["photos"]

    assert [photo["id"] for photo in legacy] == [outside_album.id, in_album.id]
    assert _ids(client.get(MAP_URL, {**TARTU, "scene": "interior"})) == [outside_album.id, in_album.id]
    assert [photo["id"] for photo in legacy_in_album] == [in_album.id]
    assert _ids(client.get(MAP_URL, {**TARTU, "album": album.id, "limit": 1})) == [in_album.id]


@pytest.mark.django_db
@pytest.mark.parametrize(
    "params",
    [
        {"sw_lat": 58.3, "sw_lon": 26.6},
        {**TARTU, "sw_lat": 58.5},
        {**TARTU, "sw_lon": 27},
        {**TARTU, "limit": 10001},
        {**TARTU, "sort": "order1"},
    ],
)
def test_v2_map_rejects_invalid_areas_and_parameters(params: dict[str, Any]) -> None:
    assert APIClient().get(MAP_URL, params).status_code == 400


@pytest.mark.django_db
def test_v2_map_liked_only_needs_login_and_marks_liked_photos() -> None:
    viewer = _make_user("v2_map_liker")
    liked = _make_photo(description="Liked", lat=58.38, lon=26.72)
    _make_photo(description="Other", lat=58.38, lon=26.72)
    PhotoLike.objects.create(photo=liked, profile=viewer.profile, level=1)

    assert APIClient().get(MAP_URL, {**TARTU, "liked_only": "true"}).status_code == 401
    response = _client_for(viewer).get(MAP_URL, {**TARTU, "liked_only": "true"})
    assert [(photo["id"], photo["viewer"]) for photo in response.json()["results"]] == [(liked.id, {"liked": True, "selected": False})]


def _legacy_like(user: User, photo: Photo) -> dict[str, Any]:
    request = RequestFactory().post("/like/", {"photo": photo.id})
    request.user = user
    request.get_user = lambda: user
    return json.loads(ajapaik_views.update_like_state(request).content)


@pytest.mark.django_db
def test_legacy_like_cycles_like_love_none_and_updates_photo_stats() -> None:
    user = _make_user("legacy_liker")
    other = _make_user("legacy_other_liker")
    photo = _make_photo(description="Liked")
    PhotoLike.objects.create(photo=photo, profile=other.profile, level=1)

    responses = [_legacy_like(user, photo) for _ in range(3)]

    assert responses == [
        {"level": 1, "likeCount": 2},
        {"level": 2, "likeCount": 2},
        {"level": 0, "likeCount": 1},
    ]
    photo.refresh_from_db()
    other_like = PhotoLike.objects.get(photo=photo)
    assert (photo.like_count, photo.first_like, photo.latest_like) == (
        1,
        other_like.created,
        other_like.created,
    )


@pytest.mark.django_db
def test_v2_photo_like_sets_and_removes_the_users_like() -> None:
    user = _make_user("v2_liker")
    other = _make_user("v2_other_liker")
    photo = _make_photo(description="Liked")
    PhotoLike.objects.create(photo=photo, profile=other.profile, level=1)
    client = _client_for(user)
    url = f"/api/v2/photos/{photo.id}/like/"

    assert APIClient().put(url, {"level": "like"}, format="json").status_code == 401
    assert client.put(url, {"level": "adore"}, format="json").status_code == 400
    assert client.put(f"/api/v2/photos/{photo.id + 1000}/like/", {"level": "like"}, format="json").status_code == 404
    liked = client.put(url, {"level": "like"}, format="json")
    loved = client.put(url, {"level": "love"}, format="json")
    loved_again = client.put(url, {"level": "love"}, format="json")

    assert liked.json() == {"liked": True, "loved": False, "like_count": 2}
    assert loved.json() == loved_again.json() == {"liked": False, "loved": True, "like_count": 3}
    assert PhotoLike.objects.filter(photo=photo, profile=user.profile).count() == 1
    assert client.get(f"/api/v2/photos/{photo.id}/").json()["viewer"]["loved"] is True

    removed = client.delete(url)
    removed_again = client.delete(url)

    assert removed.json() == removed_again.json() == {"liked": False, "loved": False, "like_count": 1}
    photo.refresh_from_db()
    assert photo.like_count == 1
