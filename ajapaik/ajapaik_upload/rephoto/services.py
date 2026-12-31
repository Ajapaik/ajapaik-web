import time
from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta
from io import BytesIO

from django.conf import settings
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone
from PIL import Image

from ajapaik.ajapaik.models import GeoTag, Licence, Photo, PhotoFlipSuggestion, Profile, _calc_trustworthiness
from ajapaik.ajapaik.photo_utils import _extract_and_save_data_from_exif

CC_BY_4_LICENCE_ID = 17
# A second upload of the same photo by the same user within this time is treated as a duplicate.
DUPLICATE_UPLOAD_WINDOW = timedelta(seconds=90)
CLIENT_UPLOAD_ID_TTL = 3600
CLIENT_UPLOAD_LOCK_TTL = 60
CLIENT_UPLOAD_LOCK_WAIT_ATTEMPTS = 30
CLIENT_UPLOAD_LOCK_WAIT_SECONDS = 0.5


@dataclass(frozen=True)
class RephotoUpload:
    """A rephoto taken by the user. ``scale_factor`` scales the image around its centre unless ``cropped_image`` is given."""

    image: UploadedFile
    cropped_image: UploadedFile | None = None
    lat: float | None = None
    lon: float | None = None
    yaw: float | None = None
    pitch: float | None = None
    roll: float | None = None
    gps_accuracy: float | None = None
    scale_factor: float | None = None
    # None uses the original photo's display text.
    description: str | None = None
    date_text: str | None = None
    date_taken: datetime | None = None


def _uploaded_id_key(client_upload_id: str) -> str:
    return f"rephoto_upload_{client_upload_id}"


@contextmanager
def client_upload_lock(client_upload_id: str | None) -> Iterator[int | None]:
    """Serialize retries of one client upload.

    Yields the id of the rephoto already uploaded with ``client_upload_id``, or None if the upload should proceed.
    """
    if not client_upload_id:
        yield None
        return
    uploaded_id = cache.get(_uploaded_id_key(client_upload_id))
    if uploaded_id:
        yield uploaded_id
        return
    lock_key = f"rephoto_lock_{client_upload_id}"
    if cache.get(lock_key):
        for _attempt in range(CLIENT_UPLOAD_LOCK_WAIT_ATTEMPTS):
            time.sleep(CLIENT_UPLOAD_LOCK_WAIT_SECONDS)
            uploaded_id = cache.get(_uploaded_id_key(client_upload_id))
            if uploaded_id:
                yield uploaded_id
                return
            if not cache.get(lock_key):
                break
    cache.set(lock_key, True, CLIENT_UPLOAD_LOCK_TTL)
    try:
        yield None
    finally:
        cache.delete(lock_key)


def remember_client_upload(client_upload_id: str | None, rephoto_id: int) -> None:
    if client_upload_id:
        cache.set(_uploaded_id_key(client_upload_id), rephoto_id, CLIENT_UPLOAD_ID_TTL)


def find_recent_duplicate(profile: Profile, photo: Photo) -> Photo | None:
    """The user's latest rephoto of ``photo`` if it was uploaded within the duplicate window."""
    return (
        Photo.objects.filter(
            rephoto_of=photo,
            user=profile,
            created__gte=timezone.now() - DUPLICATE_UPLOAD_WINDOW,
        )
        .order_by("-created")
        .first()
    )


def _add_rephoto_geotag(profile: Profile, photo: Photo, rephoto: Photo, overlay_flipped: bool) -> None:
    # A yaw of 0 is north; store it as 360 so it is not treated as missing downstream.
    azimuth = rephoto.cam_yaw
    if azimuth == 0:
        azimuth = 360.0
    trust = max(_calc_trustworthiness(profile.id) if profile else 0.1, 0.1)
    geotag = GeoTag(
        lat=rephoto.lat,
        lon=rephoto.lon,
        azimuth=azimuth,
        origin=GeoTag.REPHOTO,
        type=GeoTag.GPS,
        map_type=GeoTag.NO_MAP,
        photo=photo,
        trustworthiness=trust,
        is_correct=False,
        user=profile,
        photo_flipped=overlay_flipped,
    )
    geotag.save()
    if not photo.first_geotag:
        photo.first_geotag = rephoto.created
    photo.latest_geotag = rephoto.created
    photo.set_calculated_fields()
    if photo.azimuth is None and azimuth is not None:
        photo.azimuth = azimuth
        geotag.azimuth_correct = True
        geotag.save(update_fields=["azimuth_correct"])
    for album in photo.albums.all():
        album.geotagged_photo_count_with_subalbums = album.get_geotagged_historic_photo_queryset_with_subalbums().count()
        album.save(update_fields=["geotagged_photo_count_with_subalbums"])


def _apply_crop_or_scale(rephoto: Photo, original: Image.Image, cropped_image: UploadedFile | None) -> None:
    """Replace the image with the client's crop or a centre crop/padding by ``cam_scale_factor``, keeping the original."""
    if cropped_image:
        rephoto.image_unscaled = deepcopy(rephoto.image)
        rephoto.image.save("rephoto.jpg", ContentFile(cropped_image.read()))
    elif rephoto.cam_scale_factor:
        new_size = tuple([int(x * rephoto.cam_scale_factor) for x in original.size])
        output_file = BytesIO()
        if rephoto.cam_scale_factor < 1:
            x0 = (original.size[0] - new_size[0]) // 2
            y0 = (original.size[1] - new_size[1]) // 2
            x1 = original.size[0] - x0
            y1 = original.size[1] - y0
            new_img = original.transform(new_size, Image.EXTENT, (x0, y0, x1, y1))
            new_img.save(output_file, "JPEG", quality=95)
        elif rephoto.cam_scale_factor > 1:
            x0 = (new_size[0] - original.size[0]) // 2
            y0 = (new_size[1] - original.size[1]) // 2
            new_img = Image.new("RGB", new_size)
            new_img.paste(original, (x0, y0))
            new_img.save(output_file, "JPEG", quality=95)
        rephoto.image_unscaled = deepcopy(rephoto.image)
        rephoto.image.save(str(rephoto.image), ContentFile(output_file.getvalue()))


def add_rephoto(profile: Profile, photo: Photo, upload: RephotoUpload, overlay_flipped: bool = False) -> Photo:
    """Save a rephoto of ``photo``, geotag the original from the rephoto's location and update counters.

    ``overlay_flipped`` means the user mirrored the original photo while rephotographing; the rephoto itself is never
    flipped. Call ``complete_rephoto_upload`` after all rephotos of one upload are added.
    """
    file_obj = ContentFile(upload.image.read())
    rephoto = Photo(
        rephoto_of=photo,
        area=photo.area,
        licence=Licence.objects.get(id=CC_BY_4_LICENCE_ID),
        description=upload.description if upload.description is not None else photo.get_display_text,
        lat=upload.lat,
        lon=upload.lon,
        date=upload.date_taken,
        date_text=upload.date_text,
        user=profile,
        cam_scale_factor=round(upload.scale_factor, 6) if upload.scale_factor is not None else None,
        cam_yaw=upload.yaw,
        cam_pitch=upload.pitch,
        cam_roll=upload.roll,
        gps_accuracy=upload.gps_accuracy,
        flip=False,
    )
    rephoto.save()
    rephoto.image.save("rephoto.jpg", file_obj)
    rephoto.set_aspect_ratio()
    rephoto.find_similar()

    # Image saved to disk, can analyse now
    original = Image.open(f"{settings.MEDIA_ROOT}/{rephoto.image!s}")
    _extract_and_save_data_from_exif(rephoto)

    if rephoto.lat is not None and rephoto.lon is not None:
        _add_rephoto_geotag(profile, photo, rephoto, overlay_flipped)

    if not photo.first_rephoto:
        photo.first_rephoto = rephoto.created
    photo.latest_rephoto = rephoto.created
    photo.save()
    for album in photo.albums.all():
        album.rephoto_count_with_subalbums = album.get_rephotos_queryset_with_subalbums().count()
        album.save(update_fields=["rephoto_count_with_subalbums"])

    rephoto.image.save("rephoto.jpg", file_obj)
    _apply_crop_or_scale(rephoto, original, upload.cropped_image)
    return rephoto


def complete_rephoto_upload(profile: Profile, photo: Photo, overlay_flipped: bool) -> None:
    """Suggest flipping the original if the user mirrored it, and update the user's scores."""
    if overlay_flipped and profile and not photo.flip:
        PhotoFlipSuggestion.objects.get_or_create(photo=photo, proposer=profile, defaults={"flip": True})
    profile.update_rephoto_score()
    profile.set_calculated_fields()
