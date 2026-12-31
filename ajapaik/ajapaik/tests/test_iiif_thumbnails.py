from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from django.http import Http404
from django.test import RequestFactory, override_settings

from ajapaik.ajapaik import api as ajapaik_api
from ajapaik.ajapaik import views as ajapaik_views
from ajapaik.ajapaik.iiif_utils import (
    build_iiif_full_path,
    build_iiif_thumb_path,
    calculate_contained_size,
    compute_rephoto_crop_region,
    photo_transform_version,
    x_accel_redirect_response,
)
from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo


def _make_photo(**kwargs: Any) -> Photo:
    photo = Photo(**kwargs)
    photo.light_save()
    return photo


def _make_album(name: str = "IIIF album", **kwargs: Any) -> Album:
    album = Album(name=name, **{"atype": Album.CURATED, **kwargs})
    album.light_save()
    return album


# ---------------------------------------------------------------------------
# Pure unit tests for iiif_utils
# ---------------------------------------------------------------------------


def test_calculate_contained_size_no_upscale() -> None:
    assert calculate_contained_size(799, 538, 1024) == (799, 538)
    assert calculate_contained_size(400, 300, 400) == (400, 300)


def test_calculate_contained_size_downscale() -> None:
    assert calculate_contained_size(3220, 2063, 1024) == (1024, 656)
    assert calculate_contained_size(1000, 2000, 400) == (200, 400)


def test_calculate_contained_size_missing_dimensions() -> None:
    assert calculate_contained_size(None, None, 400) == (400, 300)
    assert calculate_contained_size(0, 500, 400) == (400, 300)


def test_compute_rephoto_crop_region_wider_rephoto() -> None:
    # 16:9 rephoto cropped to 4:3 -> 75% width centered (12.5% left offset)
    assert (
        compute_rephoto_crop_region(1600, 900, 400, 300)
        == "pct:12.5000,0,75.0000,100"
    )


def test_compute_rephoto_crop_region_taller_rephoto() -> None:
    # 1:2 rephoto cropped to 1:1 -> 50% height centered (25% top offset)
    assert (
        compute_rephoto_crop_region(1000, 2000, 400, 400)
        == "pct:0,25.0000,100,50.0000"
    )


def test_compute_rephoto_crop_region_same_or_missing() -> None:
    assert compute_rephoto_crop_region(800, 600, 400, 300) == "full"
    assert compute_rephoto_crop_region(None, 600, 400, 300) == "full"


def test_photo_transform_version() -> None:
    untouched = SimpleNamespace(flip=False, invert=False, rotated=0)
    assert photo_transform_version(untouched) == ""

    null_fields = SimpleNamespace(flip=None, invert=None, rotated=None)
    assert photo_transform_version(null_fields) == ""

    full_circle = SimpleNamespace(flip=False, invert=False, rotated=360)
    assert photo_transform_version(full_circle) == ""

    transformed = SimpleNamespace(flip=True, invert=False, rotated=90)
    assert photo_transform_version(transformed) == "f1i0r90"


@override_settings(IIIF_IMAGE_PATH_PREFIX="/iiif/3")
def test_build_iiif_paths_for_regular_and_rephoto() -> None:
    photo = SimpleNamespace(
        id=489502, width=799, height=538, flip=False, invert=False, rotated=0
    )
    assert (
        build_iiif_thumb_path(photo, 400)
        == "/iiif/3/489502/full/!400,400/0/default.jpg"
    )
    assert build_iiif_full_path(photo) == "/iiif/3/489502/full/max/0/default.jpg"

    rotated_photo = SimpleNamespace(
        id=28402, width=3220, height=2063, flip=False, invert=True, rotated=90
    )
    assert (
        build_iiif_thumb_path(rotated_photo, 1024)
        == "/iiif/3/28402/full/!1024,1024/0/default.jpg?v=f0i1r90"
    )
    assert (
        build_iiif_full_path(rotated_photo)
        == "/iiif/3/28402/full/max/0/default.jpg?v=f0i1r90"
    )

    original = SimpleNamespace(id=100, width=800, height=600)
    rephoto = SimpleNamespace(
        id=200, width=1600, height=900, flip=False, invert=False, rotated=0
    )
    assert (
        build_iiif_thumb_path(rephoto, 400, original_photo=original)
        == "/iiif/3/200/pct:12.5000,0,75.0000,100/!400,300/0/default.jpg"
    )


def test_x_accel_redirect_response() -> None:
    resp = x_accel_redirect_response("/iiif/3/489502/full/!400,400/0/default.jpg")
    assert resp.status_code == 200
    assert resp["Content-Type"] == "image/jpeg"
    assert resp["X-Accel-Redirect"] == "/iiif/3/489502/full/!400,400/0/default.jpg"
    assert resp.content == b""


# ---------------------------------------------------------------------------
# View, API, and model integration tests
# ---------------------------------------------------------------------------


@pytest.mark.django_db
@override_settings(IIIF_THUMBNAILS_ENABLED=True, IIIF_IMAGE_PATH_PREFIX="/iiif/3")
def test_image_thumb_iiif_enabled_for_historic_rephoto_and_404() -> None:
    historic = _make_photo(description="Historic", width=800, height=600)
    rephoto = _make_photo(
        description="Rephoto", rephoto_of=historic, width=1600, height=900
    )
    rf = RequestFactory()

    with patch("ajapaik.ajapaik.views.get_thumbnail") as mock_sorl:
        resp_small = ajapaik_views.image_thumb(
            rf.get("/photo-thumb/"), photo_id=historic.id, thumb_size=250
        )
        assert resp_small.status_code == 200
        assert (
            resp_small["X-Accel-Redirect"]
            == f"/iiif/3/{historic.id}/full/!400,400/0/default.jpg"
        )

        resp_large = ajapaik_views.image_thumb(
            rf.get("/photo-thumb/"), photo_id=historic.id, thumb_size=800
        )
        assert (
            resp_large["X-Accel-Redirect"]
            == f"/iiif/3/{historic.id}/full/!1024,1024/0/default.jpg"
        )

        resp_rephoto = ajapaik_views.image_thumb(
            rf.get("/photo-thumb/"), photo_id=rephoto.id, thumb_size=400
        )
        assert (
            resp_rephoto["X-Accel-Redirect"]
            == f"/iiif/3/{rephoto.id}/pct:12.5000,0,75.0000,100/!400,300/0/default.jpg"
        )

        mock_sorl.assert_not_called()

    with pytest.raises(Http404):
        ajapaik_views.image_thumb(rf.get("/photo-thumb/"), photo_id=999999999)


@pytest.mark.django_db
@override_settings(IIIF_THUMBNAILS_ENABLED=True, IIIF_IMAGE_PATH_PREFIX="/iiif/3")
def test_image_full_iiif_enabled_returns_x_accel_redirect() -> None:
    photo = _make_photo(
        description="Full", width=3000, height=2000, flip=True, rotated=90
    )
    rf = RequestFactory()
    resp = ajapaik_views.image_full(rf.get("/photo-full/"), photo_id=photo.id)
    assert resp.status_code == 200
    assert (
        resp["X-Accel-Redirect"]
        == f"/iiif/3/{photo.id}/full/max/0/default.jpg?v=f1i0r90"
    )
    assert "max-age=604800" in resp["Cache-Control"]


@pytest.mark.django_db
@override_settings(IIIF_THUMBNAILS_ENABLED=True, IIIF_IMAGE_PATH_PREFIX="/iiif/3")
def test_api_album_thumb_iiif_clamps_size_and_falls_back_to_subalbum() -> None:
    parent = _make_album(name="Parent album")
    child = _make_album(name="Subalbum", subalbum_of=parent, atype=Album.CURATED)
    photo = _make_photo(description="Album cover", width=1200, height=800)
    AlbumPhoto.objects.create(photo=photo, album=child)
    rf = RequestFactory()

    with patch("ajapaik.ajapaik.api.get_thumbnail") as mock_sorl:
        resp_min = ajapaik_api.api_album_thumb(
            rf.get("/api/album-thumb/"), album_id=parent.id, thumb_size=10
        )
        assert (
            resp_min["X-Accel-Redirect"]
            == f"/iiif/3/{photo.id}/full/!50,50/0/default.jpg"
        )

        resp_max = ajapaik_api.api_album_thumb(
            rf.get("/api/album-thumb/"), album_id=parent.id, thumb_size=9999
        )
        assert (
            resp_max["X-Accel-Redirect"]
            == f"/iiif/3/{photo.id}/full/!2048,2048/0/default.jpg"
        )
        mock_sorl.assert_not_called()


def test_get_photo_display_thumb_size_switches_on_flag() -> None:
    photo = SimpleNamespace(width=3220, height=2063, image="uploads/test.jpg")

    with (
        override_settings(IIIF_THUMBNAILS_ENABLED=True),
        patch("ajapaik.ajapaik.views.get_thumbnail") as mock_sorl,
    ):
        assert ajapaik_views._get_photo_display_thumb_size(photo) == (1024, 656)
        mock_sorl.assert_not_called()

    with (
        override_settings(IIIF_THUMBNAILS_ENABLED=False),
        patch(
            "ajapaik.ajapaik.views.get_thumbnail",
            return_value=MagicMock(size=(800, 600)),
        ) as mock_sorl,
    ):
        assert ajapaik_views._get_photo_display_thumb_size(photo) == (800, 600)
        mock_sorl.assert_called_once()


@pytest.mark.django_db
@override_settings(IIIF_THUMBNAILS_ENABLED=True)
def test_photo_model_iiif_mode_skips_sorl_in_game_json_and_legacy_helpers() -> None:
    photo = _make_photo(
        description="Game photo",
        width=2000,
        height=1000,
        image_unscaled="uploads/unscaled.jpg",
    )
    # Set by the game view for the current user.
    photo.user_already_confirmed = photo.user_already_geotagged = False
    photo.user_likes = photo.user_loves = False
    photo.user_like_count = 0

    with (
        patch("ajapaik.ajapaik.models.get_thumbnail") as mock_sorl,
        patch("ajapaik.ajapaik.models.delete") as mock_delete,
        patch("ajapaik.ajapaik.models._make_fullscreen", return_value={}),
    ):
        photo._generate_thumbnail_and_apply_action(400, "rotate", 90)
        photo._delete_legacy_thumbnails()
        game_json = Photo.get_game_json_format_photo(photo)

        mock_sorl.assert_not_called()
        mock_delete.assert_not_called()

    assert game_json["big"]["size"] == [1024, 512]
