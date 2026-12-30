import json
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.test import RequestFactory
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import GeoTag, Photo, PhotoFlipSuggestion, Points
from ajapaik.ajapaik_geotags import views as geotag_views


@pytest.fixture(autouse=True)
def _no_search_index() -> Any:
    with patch("ajapaik.ajapaik.models.connections"):
        yield


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo(**fields: Any) -> Photo:
    photo = Photo(**fields)
    photo.light_save()
    return photo


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_login(user)
    return client


def _legacy_post(view: Any, user: User, data: dict[str, Any]) -> dict[str, Any]:
    request = RequestFactory().post("/geotag/", data)
    request.user = user
    request.get_user = lambda: user
    request.session = {}
    return json.loads(view(request).content)


def _geotags_url(photo: Photo) -> str:
    return f"/api/v2/photos/{photo.id}/geotags/"


def _confirmations_url(photo: Photo) -> str:
    return f"/api/v2/photos/{photo.id}/geotag-confirmations/"


@pytest.mark.django_db
def test_legacy_geotag_add_scores_first_geotag_and_moves_photo() -> None:
    user = _make_user("legacy_geotagger")
    photo = _make_photo(description="Not yet geotagged")

    response = _legacy_post(
        geotag_views.geotag_add,
        user,
        {"photo": photo.id, "lat": 58.38, "lon": 26.72, "origin": GeoTag.GAME, "type": GeoTag.MAP, "map_type": 0},
    )

    assert response == {
        "estimated_location": [58.38, 26.72],
        "current_score": 20,
        "new_geotag_count": 1,
        "heatmap_points": [[58.38, 26.72]],
        "feedback_message": "Your suggestion was first.",
        "was_flip_successful": None,
        "flip_response": "",
    }
    geotag = GeoTag.objects.get(photo=photo)
    assert (geotag.user_id, geotag.score, geotag.trustworthiness, geotag.is_correct) == (user.id, 20, 0.001, True)
    assert Points.objects.get(geotag=geotag, action=Points.GEOTAG).points == 20
    photo.refresh_from_db()
    assert (photo.lat, photo.lon, photo.geotag_count) == (58.38, 26.72, 1)


@pytest.mark.django_db
def test_legacy_geotag_confirm_confirms_once_per_estimated_location() -> None:
    user = _make_user("legacy_confirmer")
    photo = _make_photo(description="Geotagged", lat=58.38, lon=26.72, azimuth=90)

    responses = [_legacy_post(geotag_views.geotag_confirm, user, {"photo": photo.id}) for _ in range(2)]

    assert responses == [{"message": "OK", "new_geotag_count": 1}] * 2
    geotag = GeoTag.objects.get(photo=photo)
    assert (geotag.type, geotag.lat, geotag.lon, geotag.azimuth, geotag.azimuth_correct, geotag.score) == (
        GeoTag.CONFIRMATION,
        58.38,
        26.72,
        90,
        True,
        1,
    )


@pytest.mark.django_db
def test_v2_photo_geotags_lists_geotags_newest_first() -> None:
    user = _make_user("v2_listed_geotagger")
    photo = _make_photo(description="Geotagged")
    imported = GeoTag.objects.create(
        photo=photo, lat=58.0, lon=26.0, origin=GeoTag.SOURCE, type=GeoTag.SOURCE_GEOTAG, trustworthiness=1
    )
    by_user = GeoTag.objects.create(
        photo=photo,
        user=user.profile,
        lat=58.38,
        lon=26.72,
        azimuth=0,
        is_correct=True,
        origin=GeoTag.MAP_VIEW,
        type=GeoTag.STREETVIEW,
        trustworthiness=0.5,
    )

    response = APIClient().get(_geotags_url(photo))

    assert response.status_code == 200
    results = response.json()["results"]
    assert results == [
        {
            "id": by_user.id,
            "created_at": results[0]["created_at"],
            "location": {"lat": 58.38, "lon": 26.72, "azimuth": 0.0, "is_correct": True, "azimuth_correct": False},
            "author": {
                "id": user.id,
                "display_name": user.profile.get_display_name,
                "profile_url": user.profile.get_profile_url,
            },
            "origin": "map_view",
            "type": "streetview",
        },
        {
            "id": imported.id,
            "created_at": results[1]["created_at"],
            "location": {"lat": 58.0, "lon": 26.0, "azimuth": None, "is_correct": False, "azimuth_correct": False},
            "author": None,
            "origin": "source",
            "type": "source_geotag",
        },
    ]
    assert response.json()["count"] == 2
    page = APIClient().get(f"{_geotags_url(photo)}?limit=1&offset=1").json()
    assert [geotag["id"] for geotag in page["results"]] == [imported.id]


@pytest.mark.django_db
def test_v2_photo_geotags_are_only_available_for_original_photos() -> None:
    user = _make_user("v2_rephoto_geotagger")
    rephoto = _make_photo(rephoto_of=_make_photo(description="Original"))
    client = _client_for(user)

    assert client.get(_geotags_url(rephoto)).status_code == 404
    assert client.post(_geotags_url(rephoto), {"lat": 58, "lon": 26, "origin": "game"}, format="json").status_code == 404
    assert client.post(_confirmations_url(rephoto)).status_code == 404


@pytest.mark.django_db
def test_v2_add_geotag_requires_registered_user() -> None:
    photo = _make_photo(description="Not yet geotagged")

    response = APIClient().post(_geotags_url(photo), {"lat": 58, "lon": 26, "origin": "game"}, format="json")

    assert response.status_code == 401
    assert not GeoTag.objects.exists()


@pytest.mark.django_db
def test_v2_add_geotag_validates_input() -> None:
    user = _make_user("v2_invalid_geotagger")
    photo = _make_photo(description="Not yet geotagged")

    response = _client_for(user).post(
        _geotags_url(photo),
        {"lat": 90, "lon": 26, "azimuth": 361, "origin": "source", "type": "confirmation"},
        format="json",
    )

    assert response.status_code == 400
    assert set(response.json()) == {"lat", "azimuth", "origin", "type"}
    assert not GeoTag.objects.exists()


@pytest.mark.django_db
def test_v2_add_geotag_saves_geotag_and_returns_estimated_location() -> None:
    user = _make_user("v2_geotagger")
    photo = _make_photo(description="Not yet geotagged")

    response = _client_for(user).post(
        _geotags_url(photo),
        {
            "lat": 58.38,
            "lon": 26.72,
            "azimuth": 0,
            "azimuth_line_end": {"lat": 58.39, "lon": 26.72},
            "origin": "game",
            "type": "streetview",
            "map_type": "old_maps",
            "zoom_level": 17,
            "hint_used": False,
        },
        format="json",
    )

    assert response.status_code == 201
    geotag = GeoTag.objects.get(photo=photo)
    body = response.json()
    assert body["geotag"]["id"] == geotag.id
    assert body["geotag"]["author"]["id"] == user.id
    assert (body["geotag"]["origin"], body["geotag"]["type"]) == ("game", "streetview")
    assert {key: body[key] for key in ("points", "photo_location", "geotagger_count", "feedback_message", "flip")} == {
        "points": 20,
        "photo_location": {"lat": 58.38, "lon": 26.72, "azimuth": None},
        "geotagger_count": 1,
        "feedback_message": "Your suggestion was first.",
        "flip": None,
    }
    assert (
        geotag.azimuth,
        geotag.azimuth_line_end_lat,
        geotag.azimuth_line_end_lon,
        geotag.map_type,
        geotag.zoom_level,
        geotag.photo_flipped,
    ) == (0, 58.39, 26.72, GeoTag.JUKS, 17, False)


@pytest.mark.django_db
def test_v2_add_geotag_with_flip_suggests_flipping_the_photo() -> None:
    user = _make_user("v2_flipping_geotagger")
    photo = _make_photo(description="Mirrored", flip=False)

    with patch.object(Photo, "do_flip") as do_flip:
        response = _client_for(user).post(
            _geotags_url(photo),
            {"lat": 58.38, "lon": 26.72, "origin": "gallery", "photo_flipped": True},
            format="json",
        )

    assert response.status_code == 201
    assert response.json()["flip"] == {"successful": True, "message": "Your suggestion has been saved"}
    assert PhotoFlipSuggestion.objects.get(photo=photo, proposer=user.profile).flip is True
    do_flip.assert_called_once_with()


@pytest.mark.django_db
def test_v2_geotag_confirmation_confirms_once_per_estimated_location() -> None:
    user = _make_user("v2_confirmer")
    photo = _make_photo(description="Geotagged", lat=58.38, lon=26.72)
    client = _client_for(user)

    first = client.post(_confirmations_url(photo))
    second = client.post(_confirmations_url(photo))

    assert (first.status_code, first.json()) == (201, {"geotagger_count": 1})
    assert second.status_code == 409
    assert GeoTag.objects.filter(photo=photo, user=user.profile, type=GeoTag.CONFIRMATION).count() == 1


@pytest.mark.django_db
def test_v2_geotag_confirmation_needs_a_location_and_a_registered_user() -> None:
    user = _make_user("v2_unlocated_confirmer")
    unlocated = _make_photo(description="Not yet geotagged")
    located = _make_photo(description="Geotagged", lat=58.38, lon=26.72)

    assert _client_for(user).post(_confirmations_url(unlocated)).status_code == 409
    assert APIClient().post(_confirmations_url(located)).status_code == 401
    assert not GeoTag.objects.exists()
