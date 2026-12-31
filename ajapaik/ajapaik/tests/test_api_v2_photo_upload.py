from io import BytesIO
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, override_settings
from django.utils.crypto import get_random_string
from PIL import Image
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import Album, AlbumPhoto, Licence, Photo

AUTHOR_LICENCE_ID = 17
# Legacy pages render templates that need static files without a built manifest.
SIMPLE_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}


@pytest.fixture(autouse=True)
def _upload_environment(db: Any, tmp_path: Any) -> Any:
    Licence.objects.get_or_create(id=AUTHOR_LICENCE_ID, defaults={"name": "CC BY 4.0"})
    with (
        override_settings(MEDIA_ROOT=str(tmp_path), STORAGES=SIMPLE_STORAGES),
        patch.object(Photo, "find_similar") as find_similar,
        patch("ajapaik.ajapaik.models.connections"),
    ):
        yield find_similar


def _jpeg(name: str = "old.jpg", width: int = 40, height: int = 30) -> SimpleUploadedFile:
    buffer = BytesIO()
    Image.new("RGB", (width, height), color=(100, 120, 140)).save(buffer, format="JPEG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/jpeg")


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_album(name: str, **fields: Any) -> Album:
    album = Album(name=name, atype=Album.CURATED, **fields)
    album.light_save()
    return album


def _client_for(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def test_legacy_user_upload_by_the_author_adds_the_photo_to_albums(_upload_environment: Any) -> None:
    user = _make_user("legacy_uploader")
    first, second = _make_album("First", open=True), _make_album("Second", open=True)

    response = _client_for(user).post(
        "/user-upload/",
        {"image": _jpeg(), "description": "Old town", "uploader_is_author": "on", "albums": [first.id, second.id]},
    )

    assert response.status_code == 200
    assert response.context["message"] == "Photo uploaded"
    photo = Photo.objects.get()
    assert (photo.user_id, photo.author, photo.licence_id, photo.description) == (
        user.profile.id, user.profile.get_display_name, AUTHOR_LICENCE_ID, "Old town"
    )
    assert photo.aspect_ratio == pytest.approx(40 / 30)
    _upload_environment.assert_called_once_with()
    assert set(AlbumPhoto.objects.values_list("album_id", "type", "profile_id")) == {
        (first.id, AlbumPhoto.UPLOADED, user.profile.id),
        (second.id, AlbumPhoto.UPLOADED, user.profile.id),
    }
    first.refresh_from_db()
    assert first.photo_count_with_subalbums == 1


def test_legacy_user_upload_with_licence_redirects_to_geotagging() -> None:
    user = _make_user("legacy_licensed_uploader")
    album = _make_album("Album", open=True)
    licence = Licence.objects.create(name="Public domain", is_public=True)

    response = _client_for(user).post(
        "/user-upload/",
        {"image": _jpeg(), "description": "Mill", "author": "J. Riet", "licence": licence.id,
         "albums": [album.id], "geotag": "true"},
    )

    photo = Photo.objects.get()
    assert response.status_code == 302
    assert response["Location"].endswith(f"?photo={photo.id}&locationToolsOpen=1")
    assert (photo.author, photo.licence_id) == ("J. Riet", licence.id)


def test_legacy_user_upload_needs_an_album_and_a_licence() -> None:
    client = _client_for(_make_user("legacy_incomplete_uploader"))
    album = _make_album("Album", open=True)

    no_album = client.post("/user-upload/", {"image": _jpeg(), "description": "x", "uploader_is_author": "on"})
    client.post("/user-upload/", {"image": _jpeg(), "description": "x", "albums": [album.id]})

    assert no_album.context["show_albums_error"] is True
    assert not Photo.objects.exists()


def _api_client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_v2_photo_upload_requires_a_registered_user() -> None:
    assert APIClient().post("/api/v2/photos/", {}, format="multipart").status_code == 401


def test_v2_photo_upload_by_the_author(_upload_environment: Any) -> None:
    user = _make_user("v2_uploader")
    own_private = _make_album("Mine", is_public=False, profile=user.profile)
    open_album = _make_album("Open", open=True, is_public=False)

    response = _api_client_for(user).post(
        "/api/v2/photos/",
        {"image": _jpeg(), "description": "Old town", "uploader_is_author": True,
         "author": "Ignored", "album_ids": [own_private.id, open_album.id]},
        format="multipart",
    )

    assert response.status_code == 201, response.data
    photo = Photo.objects.get(pk=response.data["id"])
    assert response.data["work"]["description"] == "Old town"
    assert (photo.user_id, photo.author, photo.licence_id) == (
        user.profile.id, user.profile.get_display_name, AUTHOR_LICENCE_ID
    )
    assert set(AlbumPhoto.objects.filter(photo=photo).values_list("album_id", "type")) == {
        (own_private.id, AlbumPhoto.UPLOADED), (open_album.id, AlbumPhoto.UPLOADED)
    }
    _upload_environment.assert_called_once_with()


def test_v2_photo_upload_validates_licence_and_albums() -> None:
    user = _make_user("v2_invalid_uploader")
    other = _make_user("v2_album_owner")
    others_private = _make_album("Private", is_public=False, profile=other.profile)
    album = _make_album("Open", open=True)
    hidden_licence = Licence.objects.create(name="Internal", is_public=False)
    client = _api_client_for(user)

    def upload(**fields: Any) -> Any:
        data = {"image": _jpeg(), "description": "Mill", "album_ids": [album.id], **fields}
        return client.post("/api/v2/photos/", data, format="multipart")

    assert list(upload().data) == ["licence_id"]
    assert list(upload(licence_id=hidden_licence.id).data) == ["licence_id"]
    assert list(upload(uploader_is_author=True, album_ids=[others_private.id]).data) == ["album_ids"]
    assert list(upload(uploader_is_author=True, album_ids=[]).data) == ["album_ids"]
    assert not Photo.objects.exists()
    licensed = upload(licence_id=Licence.objects.create(name="CC0", is_public=True).id, author="J. Riet")
    assert licensed.status_code == 201
    assert Photo.objects.get().author == "J. Riet"

