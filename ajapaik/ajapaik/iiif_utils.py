from typing import Protocol

from django.conf import settings
from django.http import HttpResponse


class IIIFPhoto(Protocol):
    id: int
    width: int | None
    height: int | None
    flip: bool | None
    invert: bool | None
    rotated: int | None


def calculate_contained_size(
    width: int | None, height: int | None, max_side: int
) -> tuple[int, int]:
    """Return (width, height) scaled to fit within max_side without upscaling."""
    if not width or not height or width <= 0 or height <= 0:
        return 400, 300

    w = float(width)
    h = float(height)
    limit = float(max_side)
    if max(w, h) <= limit:
        return int(w), int(h)

    if w >= h:
        scale = limit / w
        return int(round(limit)), max(1, int(round(h * scale)))

    scale = limit / h
    return max(1, int(round(w * scale))), int(round(limit))


def compute_rephoto_crop_region(
    rephoto_width: int | None,
    rephoto_height: int | None,
    target_width: int | None,
    target_height: int | None,
) -> str:
    """Compute centered IIIF 3.0 pct:x,y,w,h region matching target aspect ratio."""
    if (
        not rephoto_width
        or not rephoto_height
        or not target_width
        or not target_height
        or rephoto_width <= 0
        or rephoto_height <= 0
        or target_width <= 0
        or target_height <= 0
    ):
        return "full"

    target_ar = float(target_width) / float(target_height)
    rephoto_ar = float(rephoto_width) / float(rephoto_height)

    if abs(rephoto_ar - target_ar) < 1e-4:
        return "full"

    if rephoto_ar > target_ar:
        crop_w_pct = (target_ar / rephoto_ar) * 100.0
        x_pct = (100.0 - crop_w_pct) / 2.0
        return f"pct:{x_pct:.4f},0,{crop_w_pct:.4f},100"

    crop_h_pct = (rephoto_ar / target_ar) * 100.0
    y_pct = (100.0 - crop_h_pct) / 2.0
    return f"pct:0,{y_pct:.4f},100,{crop_h_pct:.4f}"


def photo_transform_version(photo: IIIFPhoto) -> str:
    """Return cache-busting token when a photo has been flipped/inverted/rotated."""
    flip = int(bool(getattr(photo, "flip", False)))
    invert = int(bool(getattr(photo, "invert", False)))
    rotated = int(getattr(photo, "rotated", 0) or 0) % 360
    if flip == 0 and invert == 0 and rotated == 0:
        return ""
    return f"f{flip}i{invert}r{rotated}"


def build_iiif_service_path(photo: IIIFPhoto) -> str:
    """Public IIIF 3.0 Image API service id of a photo; clients append region/size/rotation/quality."""
    prefix = getattr(settings, "IIIF_IMAGE_PATH_PREFIX", "/iiif/3").rstrip("/")
    return f"{prefix}/{photo.id}"


def build_iiif_thumb_path(
    photo: IIIFPhoto,
    thumb_size: int = 400,
    original_photo: IIIFPhoto | None = None,
) -> str:
    """Build internal IIIF 3.0 path for a photo or rephoto thumbnail."""
    prefix = getattr(settings, "IIIF_IMAGE_PATH_PREFIX", "/iiif/3").rstrip("/")
    if original_photo is not None:
        tw, th = calculate_contained_size(
            original_photo.width, original_photo.height, thumb_size
        )
        region = compute_rephoto_crop_region(photo.width, photo.height, tw, th)
        size_part = f"!{tw},{th}"
    else:
        region = "full"
        size_part = f"!{thumb_size},{thumb_size}"

    path = f"{prefix}/{photo.id}/{region}/{size_part}/0/default.jpg"
    version = photo_transform_version(photo)
    if version:
        path = f"{path}?v={version}"
    return path


def build_iiif_full_path(photo: IIIFPhoto) -> str:
    """Build internal IIIF 3.0 path for full-resolution JPEG serving."""
    prefix = getattr(settings, "IIIF_IMAGE_PATH_PREFIX", "/iiif/3").rstrip("/")
    path = f"{prefix}/{photo.id}/full/max/0/default.jpg"
    version = photo_transform_version(photo)
    if version:
        path = f"{path}?v={version}"
    return path


def x_accel_redirect_response(iiif_path: str) -> HttpResponse:
    """Return an Nginx X-Accel-Redirect response pointing to the IIIF endpoint."""
    response = HttpResponse(content_type="image/jpeg")
    response["X-Accel-Redirect"] = iiif_path
    return response
