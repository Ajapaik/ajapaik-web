import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

import cv2
from django.core.files.base import ContentFile
from django.urls import reverse
from django.utils.translation import gettext as _

from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo, Points, Profile, Source, Video

STILL_POINTS = 50
STILL_TYPES = "film,still,frame,snapshot,filmi,kaader,pilt"


class VideoFrameUnreadable(Exception):
    """The video has no file or no frame at the requested time."""


@dataclass(frozen=True)
class VideoStill:
    photo: Photo
    # False when a still at the same time already existed.
    created: bool


def format_video_timestamp(milliseconds: int) -> str:
    """``H:MM:SS.mmm``, as in the descriptions of stills."""
    hours, rest = divmod(milliseconds, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    return "%i:%02i:%06.3f" % (hours, minutes, rest / 1000)


def _read_frame_as_jpeg(video: Video, timestamp_ms: int) -> bytes:
    if not video.file:
        raise VideoFrameUnreadable
    capture = cv2.VideoCapture(video.file.path)
    try:
        capture.set(cv2.CAP_PROP_POS_MSEC, timestamp_ms)
        success, frame = capture.read()
    finally:
        capture.release()
    if not success:
        raise VideoFrameUnreadable
    encoded, jpeg = cv2.imencode(".jpeg", frame)
    if not encoded:
        raise VideoFrameUnreadable
    return jpeg.tobytes()


def get_or_create_video_still(
    profile: Profile,
    video: Video,
    album: Album,
    timestamp_ms: int,
    build_absolute_uri: Callable[[str], str],
) -> VideoStill:
    """The still of ``video`` at ``timestamp_ms``; a new still is added to ``album`` and earns points.

    Raises ``VideoFrameUnreadable``.
    """
    existing = Photo.objects.filter(video=video, video_timestamp=timestamp_ms).first()
    if existing is not None:
        return VideoStill(photo=existing, created=False)

    jpeg = _read_frame_as_jpeg(video, timestamp_ms)
    description = _('Still from "%(film)s" at %(time)s') % {
        "film": video.name,
        "time": format_video_timestamp(timestamp_ms),
    }
    still = Photo(
        description=description,
        user=profile,
        types=STILL_TYPES,
        video=video,
        video_timestamp=timestamp_ms,
        source=Source.objects.filter(name="AJP").first(),
    )
    still.save()
    still.source_key = still.id
    still.source_url = build_absolute_uri(reverse("photo", args=(still.id, still.get_pseudo_slug)))
    still.image.save(f"{unicodedata.normalize('NFKD', description)}.jpeg", ContentFile(jpeg))
    still.light_save()
    AlbumPhoto(album=album, photo=still, profile=profile, type=AlbumPhoto.STILL).save()
    Points(
        user=profile,
        action=Points.FILM_STILL,
        photo=still,
        album=album,
        points=STILL_POINTS,
        created=still.created,
    ).save()
    album.set_calculated_fields()
    album.light_save()
    Album.sync_parent_calculated_fields_for([album])
    still.add_to_source_album()
    return VideoStill(photo=still, created=True)
