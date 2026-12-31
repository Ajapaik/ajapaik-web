from io import BytesIO
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils.crypto import get_random_string
from PIL import Image
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import GeoTag, Licence, Photo, PhotoFlipSuggestion


@pytest.fixture(autouse=True)
def _upload_environment(db: Any, tmp_path: Any) -> Any:
    Licence.objects.get_or_create(id=17, defaults={"name": "CC BY 4.0"})
    cache.clear()
    with (
        override_settings(MEDIA_ROOT=str(tmp_path)),
        patch.object(Photo, "find_similar"),
        patch("ajapaik.ajapaik.models.connections"),
        patch("ajapaik.ajapaik_upload.rephoto.services._extract_and_save_data_from_exif"),
    ):
        yield


def _jpeg(name: str = "rephoto.jpg", width: int = 40, height: int = 30) -> SimpleUploadedFile:
    buffer = BytesIO()
    Image.new("RGB", (width, height), color=(100, 120, 140)).save(buffer, format="JPEG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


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


def _rephotos_url(photo: Photo) -> str:
    return f"/api/v2/photos/{photo.id}/rephotos/"


def test_v2_rephoto_upload_saves_rephoto_geotags_original_and_suggests_flip() -> None:
    user = _make_user("v2_rephotographer")
    original = _make_photo(description="Town hall", width=800, height=600)

    response = _client_for(user).post(
        _rephotos_url(original),
        {
            "image": _jpeg(),
            "lat": "58.38",
            "lon": "26.72",
            "yaw": "0",
            "gps_accuracy": "8.5",
            "overlay_flipped": "true",
            "captured_at": "2026-12-31T14:05:00+02:00",
        },
        format="multipart",
    )

    assert response.status_code == 201
    body = response.json()
    rephoto = Photo.objects.get(pk=body["id"])
    assert (rephoto.rephoto_of_id, rephoto.user_id, rephoto.flip, rephoto.description) == (
        original.id,
        user.id,
        False,
        "Town hall",
    )
    assert body["author"]["id"] == user.id
    assert body["captured_at"] == "2026-12-31T14:05:00+02:00"
    assert (body["camera"]["lat"], body["camera"]["gps_accuracy"]) == (58.38, 8.5)
    geotag = GeoTag.objects.get(photo=original, origin=GeoTag.REPHOTO)
    assert (geotag.user_id, geotag.azimuth, geotag.photo_flipped) == (user.id, 360.0, True)
    assert PhotoFlipSuggestion.objects.filter(photo=original, proposer=user.profile, flip=True).exists()
    original.refresh_from_db()
    assert original.latest_rephoto == rephoto.created
    assert original.date is None


def test_v2_rephoto_upload_returns_existing_rephoto_for_retries_and_quick_duplicates() -> None:
    user = _make_user("v2_retrying_rephotographer")
    original = _make_photo(description="Retried")
    client = _client_for(user)

    first = client.post(
        _rephotos_url(original), {"image": _jpeg(), "client_upload_id": "upload-1"}, format="multipart"
    )
    retry = client.post(
        _rephotos_url(original), {"image": _jpeg(), "client_upload_id": "upload-1"}, format="multipart"
    )
    duplicate = client.post(
        _rephotos_url(original), {"image": _jpeg(), "client_upload_id": "upload-2"}, format="multipart"
    )

    assert first.status_code == 201
    assert (retry.status_code, retry.json()["id"]) == (200, first.json()["id"])
    assert (duplicate.status_code, duplicate.json()["id"]) == (200, first.json()["id"])
    assert Photo.objects.filter(rephoto_of=original).count() == 1


def test_v2_rephoto_upload_validates_input_and_target() -> None:
    user = _make_user("v2_invalid_rephotographer")
    original = _make_photo(description="Original")
    rephoto = _make_photo(rephoto_of=original)
    client = _client_for(user)

    missing_image = client.post(_rephotos_url(original), {"lat": "58.38"}, format="multipart")
    not_an_image = client.post(
        _rephotos_url(original),
        {"image": SimpleUploadedFile("notes.jpg", b"not an image", content_type="image/jpeg")},
        format="multipart",
    )
    half_location = client.post(_rephotos_url(original), {"image": _jpeg(), "lat": "58.38"}, format="multipart")

    assert (missing_image.status_code, set(missing_image.json())) == (400, {"image"})
    assert (not_an_image.status_code, set(not_an_image.json())) == (400, {"image"})
    assert (half_location.status_code, set(half_location.json())) == (400, {"non_field_errors"})
    assert client.post(_rephotos_url(rephoto), {"image": _jpeg()}, format="multipart").status_code == 404
    assert APIClient().post(_rephotos_url(original), {"image": _jpeg()}, format="multipart").status_code == 401
    assert not Photo.objects.filter(rephoto_of=original).exclude(pk=rephoto.pk).exists()
