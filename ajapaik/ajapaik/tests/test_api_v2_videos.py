import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

import cv2
import numpy
import pytest
from django.contrib.auth.models import User
from django.test import Client, override_settings
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo, Points, Video
from ajapaik.ajapaik_video.services import format_video_timestamp


@pytest.fixture(autouse=True)
def _media_root(db: Any, tmp_path: Path) -> Any:
    with override_settings(MEDIA_ROOT=str(tmp_path)), patch("ajapaik.ajapaik.models.connections"):
        yield tmp_path


def _make_video(media_root: Path) -> Video:
    """A two-second video of 10 frames per second."""
    (media_root / "videos").mkdir()
    writer = cv2.VideoWriter(str(media_root / "videos" / "film.avi"), cv2.VideoWriter_fourcc(*"MJPG"), 10, (64, 48))
    for index in range(20):
        writer.write(numpy.full((48, 64, 3), index * 10, dtype=numpy.uint8))
    writer.release()
    video = Video(name="Tartu 1930", width=64, height=48, file="videos/film.avi")
    video.save()
    return video


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_album(**fields: Any) -> Album:
    album = Album(name="Films", atype=Album.CURATED, **fields)
    album.light_save()
    return album


def _api_client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_authenticate(user)
    return client


def test_format_video_timestamp_takes_minutes_within_the_hour() -> None:
    assert format_video_timestamp(3_905_250) == "1:05:05.250"


def test_legacy_video_still_creates_the_still_once(_media_root: Path) -> None:
    user = _make_user("legacy_still_maker")
    video = _make_video(_media_root)
    album = _make_album()
    client = Client()
    client.force_login(user)
    data = {"video": video.id, "album": album.id, "timestamp": 1500}

    still_id = json.loads(client.post("/video-still/", data).content)["stillId"]

    still = Photo.objects.get(pk=still_id)
    assert (still.video_id, still.video_timestamp, still.description) == (
        video.id, 1500, 'Still from "Tartu 1930" at 0:00:01.500'
    )
    assert AlbumPhoto.objects.filter(album=album, photo=still, type=AlbumPhoto.STILL).exists()
    assert json.loads(client.post("/video-still/", data).content)["stillId"] == still_id
    beyond_end = client.post("/video-still/", {**data, "timestamp": 60_000})
    assert beyond_end.status_code == 400


def test_v2_video_detail_and_still(_media_root: Path) -> None:
    user = _make_user("v2_still_maker")
    video = _make_video(_media_root)
    album = _make_album(open=True)
    client = _api_client_for(user)
    url = f"/api/v2/videos/{video.id}/stills/"

    detail = APIClient().get(f"/api/v2/videos/{video.id}/").json()
    created = client.post(url, {"album_id": album.id, "timestamp_ms": 500}, format="json")
    repeated = client.post(url, {"album_id": album.id, "timestamp_ms": 500}, format="json")

    assert (detail["name"], detail["file_url"], detail["source"]) == ("Tartu 1930", "/media/videos/film.avi", None)
    assert created.status_code == 201, created.json()
    assert created.json()["item"]["video"] == {"video_id": video.id, "timestamp_seconds": 0.5}
    assert (repeated.status_code, repeated.json()["id"]) == (200, created.json()["id"])
    assert Points.objects.get(user=user.profile, action=Points.FILM_STILL).points == 50


def test_v2_video_still_validates_album_and_time(_media_root: Path) -> None:
    owner, user = _make_user("v2_private_owner"), _make_user("v2_still_validator")
    video = _make_video(_media_root)
    private_album = _make_album(is_public=False, profile=owner.profile)
    open_album = _make_album(open=True)
    client = _api_client_for(user)
    url = f"/api/v2/videos/{video.id}/stills/"

    assert list(client.post(url, {"album_id": private_album.id, "timestamp_ms": 0}, format="json").json()) == [
        "album_id"
    ]
    assert list(client.post(url, {"album_id": open_album.id, "timestamp_ms": 60_000}, format="json").json()) == [
        "timestamp_ms"
    ]
    assert not Photo.objects.exists()
    assert APIClient().post(url, {}, format="json").status_code == 401
    assert client.post("/api/v2/videos/999999/stills/", {}, format="json").status_code == 404
