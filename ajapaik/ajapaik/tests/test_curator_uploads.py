import io
import json
import socket
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch
from urllib.error import URLError

import pytest
from django.contrib.auth.models import User
from django.test import RequestFactory, override_settings
from django.utils.crypto import get_random_string
from PIL import Image

from ajapaik.ajapaik.models import Album, Licence, Photo
from ajapaik.ajapaik_curator import remote_images
from ajapaik.ajapaik_curator import views as curator_views
from ajapaik.ajapaik_curator.remote_images import (
    RemoteImageUnavailable,
    UnsafeRemoteUrl,
    assert_public_http_url,
    fetch_remote_image,
)
from ajapaik.ajapaik_curator.uploads import upload_curator_selection


def _resolves_to(address: str) -> Any:
    family = socket.AF_INET6 if ":" in address else socket.AF_INET
    return patch.object(
        remote_images.socket,
        "getaddrinfo",
        return_value=[(family, socket.SOCK_STREAM, socket.IPPROTO_TCP, "", (address, 443))],
    )


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "ftp://example.com/a.jpg", "gopher://example.com/", "https:///no-host"],
)
def test_non_http_urls_are_rejected(url: str) -> None:
    with pytest.raises(UnsafeRemoteUrl):
        assert_public_http_url(url)


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "::1", "::ffff:127.0.0.1", "fd00::1"],
)
def test_private_addresses_are_rejected(address: str) -> None:
    with _resolves_to(address), pytest.raises(UnsafeRemoteUrl):
        assert_public_http_url("https://archive.example/image.jpg")


def test_public_http_and_https_urls_are_allowed() -> None:
    with _resolves_to("93.184.216.34"):
        assert_public_http_url("http://archive.example/image.jpg")
        assert_public_http_url("https://archive.example:8443/image.jpg")


def test_unresolvable_host_is_rejected() -> None:
    with patch.object(remote_images.socket, "getaddrinfo", side_effect=socket.gaierror), pytest.raises(
        UnsafeRemoteUrl
    ):
        assert_public_http_url("https://does-not-exist.example/image.jpg")


def test_redirect_to_private_address_is_rejected() -> None:
    handler = remote_images._PublicOnlyRedirectHandler()
    with _resolves_to("127.0.0.1"), pytest.raises(UnsafeRemoteUrl):
        handler.redirect_request(MagicMock(), None, 302, "Found", {}, "http://internal.example/")


@pytest.mark.parametrize(
    "error",
    [URLError("connection refused"), TimeoutError("timed out"), ConnectionResetError()],
)
def test_broken_archive_errors_become_remote_image_unavailable(error: Exception) -> None:
    opener = MagicMock()
    opener.open.side_effect = error
    with _resolves_to("93.184.216.34"), patch.object(remote_images, "_build_opener", return_value=opener):
        with pytest.raises(RemoteImageUnavailable):
            fetch_remote_image("https://archive.example/image.jpg", [])


def test_empty_response_is_unavailable() -> None:
    opener = MagicMock()
    opener.open.return_value.__enter__.return_value.read.return_value = b""
    with _resolves_to("93.184.216.34"), patch.object(remote_images, "_build_opener", return_value=opener):
        with pytest.raises(RemoteImageUnavailable):
            fetch_remote_image("https://archive.example/image.jpg", [])


def _jpeg_bytes() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buffer, format="JPEG")
    return buffer.getvalue()


def _selection_item(external_id: str, image_url: str) -> dict[str, Any]:
    return {
        "id": external_id,
        "title": f"Photo {external_id}",
        "imageUrl": image_url,
        "institution": "Test Archive",
        "urlToRecord": f"https://archive.example/record/{external_id}",
        "identifyingNumber": f"TA {external_id}",
    }


@pytest.mark.django_db
def test_upload_records_broken_archive_and_continues(tmp_path: Path) -> None:
    user = User.objects.create_user(username="uploader", password=get_random_string(16))
    album = Album(name="Target", profile=user.profile, atype=Album.CURATED, is_public=True)
    album.light_save()
    Licence.objects.create(pk=15, name="Unknown licence")
    broken_url = "https://broken.example/1.jpg"
    working_url = "https://working.example/2.jpg"

    def fake_fetch(url: str, headers: list[tuple[str, str]]) -> bytes:
        if url == broken_url:
            raise RemoteImageUnavailable(url)
        return _jpeg_bytes()

    with override_settings(MEDIA_ROOT=str(tmp_path)), patch(
        "ajapaik.ajapaik_curator.uploads.fetch_remote_image", side_effect=fake_fetch
    ), patch("ajapaik.ajapaik_curator.uploads.requests.post"), patch("ajapaik.ajapaik.models.connections"), patch.object(
        Photo, "find_similar"
    ):
        context = upload_curator_selection(
            user.profile,
            {"1": _selection_item("1", broken_url), "2": _selection_item("2", working_url)},
            [album.pk],
            None,
            None,
            "https://ajapaik.example/game",
        )

    assert context["photos"]["1"]["success"] is False
    assert broken_url in context["photos"]["1"]["error"]
    assert context["photos"]["2"]["success"] is True
    assert list(Photo.objects.values_list("external_id", flat=True)) == ["2"]


def _legacy_upload_request(user: User, data: dict[str, Any]) -> Any:
    request = RequestFactory().post("/curator/photo-upload/", data)
    request.user = user
    request.get_user = lambda: user
    return request


@pytest.mark.django_db
def test_legacy_upload_view_rejects_missing_selection_and_albums() -> None:
    user = User.objects.create_user(username="legacy_uploader", password=get_random_string(16))
    album = Album(name="Target", profile=user.profile, atype=Album.CURATED, is_public=True)
    album.light_save()
    selection = json.dumps({"1": _selection_item("1", "https://archive.example/1.jpg")})

    with patch.object(curator_views, "upload_curator_selection") as upload:
        no_selection = curator_views.curator_photo_upload_handler(
            _legacy_upload_request(user, {"albums": [album.pk]})
        )
        no_albums = curator_views.curator_photo_upload_handler(
            _legacy_upload_request(user, {"selection": selection})
        )

    assert json.loads(no_selection.content) == {"error": "Please add pictures to your album"}
    assert json.loads(no_albums.content) == {"error": "Not enough data submitted"}
    upload.assert_not_called()


@pytest.mark.django_db
def test_legacy_upload_view_passes_request_values_to_shared_upload() -> None:
    user = User.objects.create_user(username="legacy_uploader_ok", password=get_random_string(16))
    album = Album(name="Target", profile=user.profile, atype=Album.CURATED, is_public=True)
    album.light_save()
    selection = {"7": _selection_item("7", "https://archive.example/7.jpg")}
    legacy_context = {"photos": {"7": {"success": True}}, "album_id": album.pk}

    with patch.object(curator_views, "upload_curator_selection", return_value=legacy_context) as upload:
        response = curator_views.curator_photo_upload_handler(
            _legacy_upload_request(
                user,
                {
                    "selection": json.dumps(selection),
                    "albums": [album.pk],
                    "autoAlbumId": "12",
                    "eteraToken": "token",
                },
            )
        )

    assert json.loads(response.content) == legacy_context
    profile, sent_selection, album_ids, auto_album_id, etera_token, game_url = upload.call_args.args
    assert profile == user.profile
    assert sent_selection == selection
    assert (album_ids, auto_album_id, etera_token) == ([str(album.pk)], "12", "token")
    assert game_url.startswith("http://testserver/")
