import json
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils.crypto import get_random_string

from ajapaik.ajapaik.models import Album, AlbumPhoto, DifficultyFeedback, GeoTag, Photo, Skip

STREAM_URL = "/stream/"
NEXT_PHOTO_URL = "/api/v2/geotagging/next-photo/"


@pytest.fixture(autouse=True)
def _game_settings(settings: Any) -> Any:
    # Game JSON sizes images from width/height instead of sorl thumbnails of real files.
    settings.IIIF_THUMBNAILS_ENABLED = True
    with patch("ajapaik.ajapaik.models.connections"):
        yield


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo(**fields: Any) -> Photo:
    photo = Photo(description="Street", width=800, height=600, **fields)
    photo.light_save()
    return photo


def _client_for(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _geotag(user: User, photo: Photo, **fields: Any) -> GeoTag:
    return GeoTag.objects.create(
        user=user.profile, photo=photo, lat=58.38, lon=26.72, trustworthiness=0.5, origin=GeoTag.GAME, **fields
    )


def _stream(client: Client, **params: Any) -> dict[str, Any]:
    return json.loads(client.get(STREAM_URL, params).content)


@pytest.mark.django_db
def test_legacy_stream_gives_novices_the_easiest_unseen_photo_and_skips_are_remembered() -> None:
    user = _make_user("legacy_novice")
    hard = _make_photo(suggestion_level=3)
    easy_unsure = _make_photo(suggestion_level=1, confidence=0.1)
    easy_sure = _make_photo(suggestion_level=1, confidence=0.9)
    _make_photo(rephoto_of=easy_sure)
    client = _client_for(user)

    first = _stream(client)
    assert (first["photo"]["id"], first["userSeenAll"], first["nothingMoreToShow"]) == (easy_sure.id, False, False)
    assert {"userAlreadyGeotagged", "userAlreadyConfirmed", "totalGeotags", "big"} <= set(first["photo"])
    easy_sure.refresh_from_db()
    assert easy_sure.view_count == 1

    client.post("/geotag/add/", {"photo_id": easy_sure.id})
    assert Skip.objects.filter(user=user.profile, photo=easy_sure).exists()
    assert _stream(client)["photo"]["id"] == easy_unsure.id
    _geotag(user, easy_unsure)
    assert _stream(client)["photo"]["id"] == hard.id
    _geotag(user, hard)

    seen_all = _stream(client)
    assert seen_all["userSeenAll"] is True
    assert seen_all["photo"]["id"] in {hard.id, easy_unsure.id, easy_sure.id}


@pytest.mark.django_db
def test_legacy_stream_limits_to_album_with_subalbums_and_shows_a_requested_photo() -> None:
    user = _make_user("legacy_album_player")
    album = Album(name="Tartu", atype=Album.CURATED)
    album.light_save()
    subalbum = Album(name="Tartu streets", atype=Album.CURATED, subalbum_of=album)
    subalbum.light_save()
    in_subalbum = _make_photo()
    outside = _make_photo(suggestion_level=0)
    AlbumPhoto.objects.create(album=subalbum, photo=in_subalbum)
    _geotag(user, outside, type=GeoTag.MAP)
    client = _client_for(user)

    assert _stream(client, album=album.id)["photo"]["id"] == in_subalbum.id
    requested = _stream(client, photo=outside.id)["photo"]
    assert (requested["id"], requested["userAlreadyGeotagged"]) == (outside.id, True)


@pytest.mark.django_db
def test_legacy_stream_shows_experienced_users_skipped_photos_from_earlier_sessions() -> None:
    user = _make_user("legacy_expert")
    trusted_photos = [_make_photo() for _ in range(3)]
    for photo in trusted_photos:
        _geotag(user, photo, is_correct=True)
    skipped = _make_photo()
    Skip.objects.create(user=user.profile, photo=skipped)

    response = _stream(_client_for(user))

    assert (response["photo"]["id"], response["userSeenAll"], response["nothingMoreToShow"]) == (
        skipped.id, True, False
    )


@pytest.mark.django_db
def test_legacy_difficulty_feedback_uses_last_geotag_and_updates_suggestion_level() -> None:
    user = _make_user("legacy_difficulty")
    photo = _make_photo()
    client = _client_for(user)

    assert client.post("/difficulty-feedback/", {"photo_id": photo.id, "level": 3}).content == b"OK"
    assert not DifficultyFeedback.objects.exists()
    geotag = _geotag(user, photo)
    client.post("/difficulty-feedback/", {"photo_id": photo.id, "level": 3})

    feedback = DifficultyFeedback.objects.get()
    assert (feedback.photo_id, feedback.level, feedback.geotag_id) == (photo.id, 3, geotag.id)
    photo.refresh_from_db()
    assert photo.suggestion_level == 3


def _next_photo(client: Client, **params: Any) -> dict[str, Any]:
    response = client.get(NEXT_PHOTO_URL, params)
    assert response.status_code == 200, response.content
    return response.json()


@pytest.mark.django_db
def test_next_photo_requires_a_registered_user() -> None:
    assert Client().get(NEXT_PHOTO_URL).status_code == 401


@pytest.mark.django_db
def test_next_photo_orders_like_the_legacy_game_and_skips_last_for_the_session() -> None:
    user = _make_user("v2_novice")
    other = _make_user("v2_other")
    hard = _make_photo(suggestion_level=3)
    easy = _make_photo(suggestion_level=1, lat=58.38, lon=26.72)
    _geotag(other, easy, azimuth=90)
    _geotag(other, easy)
    client = _client_for(user)

    first = _next_photo(client)
    assert first["photo"]["id"] == easy.id
    assert first["photo"]["viewer"] == {"liked": False, "loved": False, "has_geotagged": False, "selected": False}
    assert first["geotagging"] == {
        "geotagger_count": 1,
        "geotagger_with_azimuth_count": 1,
        "viewer_can_confirm_location": True,
    }
    assert first["progress"] == {"user_seen_all": False, "nothing_more_to_show": False}
    easy.refresh_from_db()
    assert easy.view_count == 1

    assert client.post(f"/api/v2/photos/{easy.id}/geotagging-skips/").status_code == 204
    assert Skip.objects.filter(user=user.profile, photo=easy).exists()
    assert _next_photo(client)["photo"]["id"] == hard.id
    _geotag(user, hard)
    assert _next_photo(client)["progress"]["user_seen_all"] is True


@pytest.mark.django_db
def test_next_photo_without_photos_and_query_validation() -> None:
    user = _make_user("v2_empty")
    owner = _make_user("v2_album_owner")
    private_album = Album(name="Private", atype=Album.CURATED, is_public=False, profile=owner.profile)
    private_album.light_save()
    client = _client_for(user)

    assert _next_photo(client) == {
        "photo": None,
        "geotagging": None,
        "progress": {"user_seen_all": True, "nothing_more_to_show": False},
    }
    assert client.get(NEXT_PHOTO_URL, {"album": private_album.id}).status_code == 400
    assert _next_photo(_client_for(owner), album=private_album.id)["photo"] is None


@pytest.mark.django_db
def test_next_photo_is_limited_to_the_album_and_its_subalbums() -> None:
    user = _make_user("v2_album_player")
    album = Album(name="Tartu", atype=Album.CURATED)
    album.light_save()
    subalbum = Album(name="Tartu streets", atype=Album.CURATED, subalbum_of=album)
    subalbum.light_save()
    in_subalbum = _make_photo(suggestion_level=2)
    _make_photo(suggestion_level=0)
    AlbumPhoto.objects.create(album=subalbum, photo=in_subalbum)

    assert _next_photo(_client_for(user), album=album.id)["photo"]["id"] == in_subalbum.id


@pytest.mark.django_db
def test_geotagging_state_shows_whether_the_location_can_be_confirmed() -> None:
    user = _make_user("v2_confirmer")
    photo = _make_photo(lat=58.38, lon=26.72)
    client = _client_for(user)
    url = f"/api/v2/photos/{photo.id}/geotagging/"

    assert client.get(url).json()["viewer_can_confirm_location"] is True
    assert client.post(f"/api/v2/photos/{photo.id}/geotag-confirmations/").status_code == 201
    assert client.get(url).json() == {
        "geotagger_count": 1,
        "geotagger_with_azimuth_count": 0,
        "viewer_can_confirm_location": False,
    }
    assert client.get(f"/api/v2/photos/{_make_photo(rephoto_of=photo).id}/geotagging/").status_code == 404


@pytest.mark.django_db
def test_difficulty_feedback_uses_the_latest_geotag_of_this_photo() -> None:
    user = _make_user("v2_difficulty")
    photo = _make_photo()
    other_photo = _make_photo()
    client = _client_for(user)
    url = f"/api/v2/photos/{photo.id}/difficulty-feedback/"
    _geotag(user, other_photo)

    assert client.post(url, {"level": 3}, content_type="application/json").status_code == 409
    _geotag(user, photo)
    geotag = _geotag(user, photo)
    assert client.post(url, {"level": 4}, content_type="application/json").status_code == 400

    response = client.post(url, {"level": 3}, content_type="application/json")

    assert (response.status_code, response.json()) == (201, {"level": 3, "suggestion_level": 3.0})
    feedback = DifficultyFeedback.objects.get()
    assert (feedback.photo_id, feedback.geotag_id) == (photo.id, geotag.id)

