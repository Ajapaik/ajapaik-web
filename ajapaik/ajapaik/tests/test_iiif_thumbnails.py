from types import SimpleNamespace

from django.test import override_settings

from ajapaik.ajapaik.iiif_utils import (
    build_iiif_full_path,
    build_iiif_thumb_path,
    calculate_contained_size,
    compute_rephoto_crop_region,
    photo_transform_version,
    x_accel_redirect_response,
)


def test_calculate_contained_size_no_upscale():
    assert calculate_contained_size(799, 538, 1024) == (799, 538)
    assert calculate_contained_size(400, 300, 400) == (400, 300)


def test_calculate_contained_size_downscale():
    assert calculate_contained_size(3220, 2063, 1024) == (1024, 656)
    assert calculate_contained_size(1000, 2000, 400) == (200, 400)


def test_calculate_contained_size_missing_dimensions():
    assert calculate_contained_size(None, None, 400) == (400, 300)
    assert calculate_contained_size(0, 500, 400) == (400, 300)


def test_compute_rephoto_crop_region_wider_rephoto():
    # 16:9 rephoto cropped to 4:3 -> 75% width centered (12.5% left offset)
    assert compute_rephoto_crop_region(1600, 900, 400, 300) == "pct:12.5000,0,75.0000,100"


def test_compute_rephoto_crop_region_taller_rephoto():
    # 1:2 rephoto cropped to 1:1 -> 50% height centered (25% top offset)
    assert compute_rephoto_crop_region(1000, 2000, 400, 400) == "pct:0,25.0000,100,50.0000"


def test_compute_rephoto_crop_region_same_or_missing():
    assert compute_rephoto_crop_region(800, 600, 400, 300) == "full"
    assert compute_rephoto_crop_region(None, 600, 400, 300) == "full"


def test_photo_transform_version():
    untouched = SimpleNamespace(flip=False, invert=False, rotated=0)
    assert photo_transform_version(untouched) == ""

    null_fields = SimpleNamespace(flip=None, invert=None, rotated=None)
    assert photo_transform_version(null_fields) == ""

    full_circle = SimpleNamespace(flip=False, invert=False, rotated=360)
    assert photo_transform_version(full_circle) == ""

    transformed = SimpleNamespace(flip=True, invert=False, rotated=90)
    assert photo_transform_version(transformed) == "f1i0r90"


@override_settings(IIIF_IMAGE_PATH_PREFIX="/iiif/3")
def test_build_iiif_paths_for_regular_and_rephoto():
    photo = SimpleNamespace(id=489502, width=799, height=538, flip=False, invert=False, rotated=0)
    assert build_iiif_thumb_path(photo, 400) == "/iiif/3/489502/full/!400,400/0/default.jpg"
    assert build_iiif_full_path(photo) == "/iiif/3/489502/full/max/0/default.jpg"

    rotated_photo = SimpleNamespace(id=28402, width=3220, height=2063, flip=False, invert=True, rotated=90)
    assert build_iiif_thumb_path(rotated_photo, 1024) == "/iiif/3/28402/full/!1024,1024/0/default.jpg?v=f0i1r90"
    assert build_iiif_full_path(rotated_photo) == "/iiif/3/28402/full/max/0/default.jpg?v=f0i1r90"

    original = SimpleNamespace(id=100, width=800, height=600)
    rephoto = SimpleNamespace(id=200, width=1600, height=900, flip=False, invert=False, rotated=0)
    assert (
        build_iiif_thumb_path(rephoto, 400, original_photo=original)
        == "/iiif/3/200/pct:12.5000,0,75.0000,100/!400,300/0/default.jpg"
    )


def test_x_accel_redirect_response():
    resp = x_accel_redirect_response("/iiif/3/489502/full/!400,400/0/default.jpg")
    assert resp.status_code == 200
    assert resp["Content-Type"] == "image/jpeg"
    assert resp["X-Accel-Redirect"] == "/iiif/3/489502/full/!400,400/0/default.jpg"
    assert resp.content == b""
