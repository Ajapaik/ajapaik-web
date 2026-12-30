import datetime
import logging
import os
import traceback
from dataclasses import dataclass, field
from typing import Any

import requests
from django.conf import settings
from django.core.files.base import ContentFile
from django.db.models import F
from django.db.transaction import atomic
from django.utils import timezone
from django.utils.translation import gettext as _
from PIL import Image, ImageOps

from ajapaik.ajapaik.forms import CuratorPhotoUploadForm
from ajapaik.ajapaik.fotis_utils import parse_fotis_timestamp_data
from ajapaik.ajapaik.models import (
    Album,
    AlbumPhoto,
    ApplicationException,
    Dating,
    GeoTag,
    Licence,
    Photo,
    Points,
    Profile,
    Source,
)
from ajapaik.ajapaik.utils import ImportBlacklistService
from ajapaik.ajapaik_curator.remote_images import (
    RemoteImageUnavailable,
    UnsafeRemoteUrl,
    fetch_remote_image,
)
from ajapaik.ajapaik_curator.utils import _get_licence_name_from_url

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CuratorUploadPhoto:
    """One search result the curator wants to import, in the shape of ``CuratorPhotoUploadForm``."""

    id: str
    image_url: str
    identifying_number: str
    title: str = ""
    creators: str = ""
    institution: str = ""
    url_to_record: str = ""
    collections: str = ""
    date: str = ""
    types: str = ""
    keywords: str = ""
    flip: bool = False
    invert: bool = False
    stereo: bool = False
    rotated: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    licence: str = ""
    licence_url: str = ""
    persons: list[str] = field(default_factory=list)
    start_date: str = ""
    end_date: str = ""
    date_start_accuracy: str = ""
    date_end_accuracy: str = ""

    def to_form_data(self) -> dict[str, Any]:
        """The camelCase dictionary ``CuratorPhotoUploadForm`` and the legacy selection use."""
        return {
            "id": self.id,
            "title": self.title,
            "creators": self.creators,
            "imageUrl": self.image_url,
            "institution": self.institution,
            "urlToRecord": self.url_to_record,
            "identifyingNumber": self.identifying_number,
            "collections": self.collections,
            "date": self.date,
            "types": self.types,
            "keywords": self.keywords,
            "flip": self.flip,
            "invert": self.invert,
            "stereo": self.stereo,
            "rotated": self.rotated,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "licence": self.licence,
            "licenceUrl": self.licence_url,
            "persons": self.persons,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "date_start_accuracy": self.date_start_accuracy,
            "date_end_accuracy": self.date_end_accuracy,
        }


@dataclass(frozen=True)
class CuratorUploadPhotoResult:
    success: bool
    message: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class CuratorUploadResult:
    album_id: int | None
    auto_album_id: int | None
    total_points_for_curating: int
    photos: list[CuratorUploadPhotoResult]


def upload_curator_photos(
    profile: Profile,
    photos: list[CuratorUploadPhoto],
    album_ids: list[int],
    auto_album_id: int | None,
    etera_token: str | None,
    game_url: str,
) -> CuratorUploadResult:
    """Import photos into the given albums; results are returned in the order of ``photos``."""
    selection = {str(index): photo.to_form_data() for index, photo in enumerate(photos)}
    context = upload_curator_selection(
        profile, selection, album_ids, auto_album_id, etera_token, game_url
    )
    photo_results = []
    for index in range(len(photos)):
        photo_context = context["photos"].get(str(index), {})
        photo_results.append(
            CuratorUploadPhotoResult(
                success=bool(photo_context.get("success")),
                message=photo_context.get("message"),
                error=photo_context.get("error"),
            )
        )
    return CuratorUploadResult(
        album_id=context.get("album_id"),
        auto_album_id=context.get("auto_album_id"),
        total_points_for_curating=context.get("total_points_for_curating", 0),
        photos=photo_results,
    )


def upload_curator_selection(
    profile: Profile,
    selection: dict[str, dict[str, Any]],
    album_ids: list[Any],
    auto_album_id: Any,
    etera_token: str | None,
    game_url: str,
) -> dict[str, Any]:
    """Import photos picked in the curator into the given albums.

    Returns the legacy curator response: per-photo results under "photos",
    plus "album_id", "auto_album_id" and "total_points_for_curating".
    """
    context: dict[str, Any] = {"photos": {}}
    source_id = None

    total_points_for_curating = 0
    general_albums = Album.objects.filter(id__in=album_ids)
    context["album_id"] = general_albums[0].pk if general_albums else None

    # 15 => unknown copyright
    unknown_licence = Licence.objects.get(pk=15)
    flickr_licence = Licence.objects.filter(
        url="https://www.flickr.com/commons/usage/"
    ).first()
    import_blacklist_service = ImportBlacklistService()

    # UGLY! WE should only create in ATOMIC blocks...
    if auto_album_id:
        default_album = Album.objects.filter(
            pk=auto_album_id, profile=profile, atype=Album.AUTO
        ).first()
    else:
        default_album = Album.objects.create(
            name=f"{profile.id!s}-{timezone.now()!s}",
            atype=Album.AUTO,
            profile=profile,
            is_public=False,
        )

    context["auto_album_id"] = default_album.pk

    all_curating_points = []
    awarded_curator_points = []

    source_names_ids = dict(Source.objects.values_list("name", "id"))
    source_description_ids = dict(Source.objects.values_list("description", "id"))
    licence_name_ids = dict(Licence.objects.values_list("name", "id"))
    licence_url_ids = dict(Licence.objects.values_list("url", "id"))

    for k, v in selection.items():
        upload_form = CuratorPhotoUploadForm(v)

        if not upload_form.is_valid():
            context["photos"][k] = {}
            context["photos"][k]["error"] = _(
                "Error uploading file: %s (%s)"
                % (upload_form.errors, upload_form.cleaned_data["imageUrl"])
            )
            context["total_points_for_curating"] = total_points_for_curating
            return context

        source_key = upload_form.cleaned_data["identifyingNumber"]
        institution = upload_form.cleaned_data.get("institution")
        licence = upload_form.cleaned_data.get("licence")
        licence_url = upload_form.cleaned_data.get("licenceUrl")

        if source_key and import_blacklist_service.is_blacklisted(source_key):
            context["photos"][k] = {
                "error": _(
                    f"Could not import picture, as it is blacklisted from being imported: {upload_form.cleaned_data['imageUrl']}"
                )
            }
            context["photos"][k]["success"] = False
            continue

        if institution == "Flickr Commons":
            licence_id = flickr_licence.id
        elif institution and institution.split(",")[0] == "ETERA":
            institution = "TLÜAR ETERA"
        elif not institution and licence:  # For Finna
            licence_id = licence_name_ids.get(licence) or licence_url_ids.get(
                licence_url
            )

            if not licence_id:
                licence_name = (
                    licence
                    if licence != licence_url
                    else _get_licence_name_from_url(licence_url)
                )

                licence = Licence(
                    name=licence_name, url=upload_form.cleaned_data["licenceUrl"]
                )
                licence.save()
        else:
            licence = unknown_licence
            source_id = source_names_ids.get("AJP")

        if upload_form.cleaned_data.get("institution") and institution:
            source_id = source_description_ids.get(institution)

            if not source_id:
                source_id = Source.objects.create(
                    name=institution, description=institution
                ).id
                source_description_ids[institution] = source_id

        if not licence:
            licence = unknown_licence

        if upload_form.cleaned_data["id"]:
            if upload_form.cleaned_data["collections"] == "DIGAR":
                incoming_muis_id = source_key
            else:
                incoming_muis_id = upload_form.cleaned_data["id"]

            if "ETERA" in institution:
                upload_form.cleaned_data["types"] = "photo"

            if (
                "_" in incoming_muis_id
                and not ("finna.fi" in upload_form.cleaned_data["urlToRecord"])
                and not ("europeana.eu" in upload_form.cleaned_data["urlToRecord"])
            ):
                muis_id = incoming_muis_id.split("_")[0]
                muis_media_id = incoming_muis_id.split("_")[1]
            else:
                muis_id = incoming_muis_id
                muis_media_id = None

            if upload_form.cleaned_data["collections"] == "DIGAR":
                source_key = (
                    f"nlib-digar:{upload_form.cleaned_data['identifyingNumber']}"
                )
                muis_media_id = 1

            existing_photos = Photo.objects.filter(
                source_id=source_id, external_id=muis_id
            )
            if muis_media_id:
                existing_photo = existing_photos.filter(
                    external_sub_id=muis_media_id
                ).first()
            else:
                existing_photo = existing_photos.first()

            if existing_photo:
                if general_albums.exists():
                    for a in general_albums:
                        ap = AlbumPhoto(
                            photo=existing_photo,
                            album=a,
                            profile=profile,
                            type=AlbumPhoto.RECURATED,
                        )
                        ap.save()
                        points_for_recurating = Points(
                            user=profile,
                            action=Points.PHOTO_RECURATION,
                            photo=existing_photo,
                            points=30,
                            album=general_albums[0],
                            created=timezone.now(),
                        )
                        points_for_recurating.save()
                        all_curating_points.append(points_for_recurating)
                dap = AlbumPhoto(
                    photo=existing_photo,
                    album=default_album,
                    profile=profile,
                    type=AlbumPhoto.RECURATED,
                )
                dap.save()
                context["photos"][k] = {}
                context["photos"][k]["success"] = True
                context["photos"][k]["message"] = _("Photo already exists in Ajapaik")

            else:
                if upload_form.cleaned_data["date"] == "[]":
                    upload_form.cleaned_data["date"] = None

                photo_path = None
                try:
                    with atomic():
                        photo = Photo.objects.create(
                            user=profile,
                            author=upload_form.cleaned_data["creators"],
                            description=upload_form.cleaned_data["title"].rstrip(),
                            source_id=source_id,
                            types=upload_form.cleaned_data["types"]
                            if upload_form.cleaned_data["types"]
                            else None,
                            keywords=upload_form.cleaned_data["keywords"].strip()
                            if upload_form.cleaned_data["keywords"]
                            else None,
                            date_text=upload_form.cleaned_data["date"]
                            if upload_form.cleaned_data["date"]
                            else None,
                            licence=licence,
                            external_id=muis_id,
                            external_sub_id=muis_media_id,
                            source_key=source_key,
                            source_url=upload_form.cleaned_data["urlToRecord"],
                            flip=upload_form.cleaned_data["flip"],
                            invert=upload_form.cleaned_data["invert"],
                            stereo=upload_form.cleaned_data["stereo"],
                            rotated=upload_form.cleaned_data["rotated"],
                        )

                        if upload_form.cleaned_data["collections"] == "DIGAR":
                            photo.image = f"uploads/DIGAR_{str(photo.source_key).split(':')[1]}_1.jpg"
                        else:
                            img_content = None
                            if institution == "Fotis" and muis_id:
                                try:
                                    meediateek_url = f"https://www.meediateek.ee/photo/full?id={muis_id}"
                                    meediateek_headers = {
                                        "User-Agent": settings.UA,
                                        "Referer": f"https://www.meediateek.ee/photo/view?id={muis_id}",
                                    }
                                    res = requests.get(
                                        meediateek_url,
                                        headers=meediateek_headers,
                                        timeout=15,
                                        allow_redirects=False,
                                    )
                                    if (
                                        res.status_code == 200
                                        and "image"
                                        in res.headers.get("Content-Type", "")
                                    ):
                                        img_content = res.content
                                except Exception:
                                    img_content = None

                            if not img_content:
                                headers = [("User-Agent", settings.UA)]

                                if etera_token:
                                    headers.append(
                                        ("Authorization", f"Bearer {etera_token}")
                                    )
                                img_content = fetch_remote_image(
                                    upload_form.cleaned_data["imageUrl"], headers
                                )

                            if "ETERA" in photo.source.description:
                                img = ContentFile(img_content)
                                photo.image_no_watermark.save("etera.jpg", img)
                                photo.watermark()
                            else:
                                photo.image.save("muis.jpg", ContentFile(img_content))

                        if photo.invert or photo.rotated or photo.flip:
                            photo_path = f"{settings.MEDIA_ROOT}/{photo.image!s}"
                            img = Image.open(photo_path)

                            if photo.invert:
                                inverted_grayscale_image = ImageOps.invert(img).convert(
                                    "L"
                                )
                                inverted_grayscale_image.save(photo_path)
                            if photo.rotated:
                                rot = img.rotate(photo.rotated, expand=1)
                                rot.save(photo_path)
                                photo.width, photo.height = rot.size
                            if photo.flip:
                                flipped_image = img.transpose(Image.FLIP_LEFT_RIGHT)
                                flipped_image.save(photo_path)

                        context["photos"][k] = {}
                        context["photos"][k]["message"] = _("OK")

                        lat = upload_form.cleaned_data.get("latitude")
                        lng = upload_form.cleaned_data.get("longitude")

                        gt_exists = GeoTag.objects.filter(
                            type=GeoTag.SOURCE_GEOTAG,
                            photo__source_key=photo.source_key,
                        ).exists()

                        if lat and lng and not gt_exists:
                            source_geotag = GeoTag(
                                lat=lat,
                                lon=lng,
                                origin=GeoTag.SOURCE,
                                type=GeoTag.SOURCE_GEOTAG,
                                map_type=GeoTag.NO_MAP,
                                photo=photo,
                                is_correct=True,
                                trustworthiness=0.07,
                            )
                            source_geotag.save()
                            photo.latest_geotag = source_geotag.created
                            photo.set_calculated_fields()

                        photo.image
                        photo.save()
                        photo.add_to_source_album()
                        photo.find_similar()
                        points_for_curating = Points.objects.create(
                            action=Points.PHOTO_CURATION,
                            photo=photo,
                            points=50,
                            user=profile,
                            created=photo.created,
                            album=general_albums[0],
                        )
                        awarded_curator_points.append(points_for_curating)

                        if general_albums.exists():
                            for a in general_albums:
                                ap = AlbumPhoto(
                                    photo=photo,
                                    album=a,
                                    profile=profile,
                                    type=AlbumPhoto.CURATED,
                                )
                                ap.save()

                                if not a.cover_photo:
                                    a.cover_photo = photo
                                    a.light_save()

                            for b in general_albums[1:]:
                                points_for_curating = Points.objects.create(
                                    action=Points.PHOTO_RECURATION,
                                    photo=photo,
                                    points=30,
                                    user=profile,
                                    created=photo.created,
                                    album=b,
                                )
                                awarded_curator_points.append(points_for_curating)
                                all_curating_points.append(points_for_curating)

                        AlbumPhoto.objects.create(
                            photo=photo,
                            album=default_album,
                            profile=profile,
                            type=AlbumPhoto.CURATED,
                        )
                        persons = upload_form.cleaned_data.get("persons", [])

                        if persons:
                            existing_albums = Album.objects.filter(
                                name__in=persons, atype=Album.PERSON
                            )
                            album_ids = list(
                                existing_albums.values_list("id", flat=True)
                            )

                            for album in existing_albums:
                                AlbumPhoto.objects.create(
                                    photo=photo,
                                    album=album,
                                    type=AlbumPhoto.FACE_TAGGED,
                                )

                            existing_names = existing_albums.values_list(
                                "name", flat=True
                            )
                            new_names = list(set(persons) - set(existing_names))

                            for person_name in new_names:
                                album = Album.objects.create(
                                    name=person_name,
                                    atype=Album.PERSON,
                                )
                                album_ids.append(album.id)
                                AlbumPhoto.objects.create(
                                    photo=photo,
                                    album=album,
                                    type=AlbumPhoto.FACE_TAGGED,
                                )

                            affected_albums = Album.objects.filter(id__in=album_ids)
                            affected_albums.update(
                                photo_count_with_subalbums=F(
                                    "photo_count_with_subalbums"
                                )
                                + 1
                            )

                            if lat and lng:
                                affected_albums.update(
                                    geotagged_photo_count_with_subalbums=F(
                                        "geotagged_photo_count_with_subalbums"
                                    )
                                    + 1
                                )

                            affected_albums_without_photo = affected_albums.filter(
                                cover_photo=None
                            )
                            affected_albums_without_photo.update(cover_photo=photo)

                        start_date = upload_form.cleaned_data.get("start_date")
                        end_date = upload_form.cleaned_data.get("end_date")

                        if start_date or end_date:
                            date_start_accuracy = upload_form.cleaned_data.get(
                                "date_start_accuracy"
                            )
                            date_end_accuracy = upload_form.cleaned_data.get(
                                "date_end_accuracy"
                            )

                            start_accuracy, raw_start_pattern = (
                                parse_fotis_timestamp_data(date_start_accuracy)
                            )
                            end_accuracy, raw_end_pattern = parse_fotis_timestamp_data(
                                date_end_accuracy
                            )

                            raw_start = (
                                datetime.datetime.fromisoformat(start_date).strftime(
                                    raw_start_pattern
                                )
                                if start_date
                                else None
                            )
                            raw_end = (
                                datetime.datetime.fromisoformat(end_date).strftime(
                                    raw_end_pattern
                                )
                                if end_date
                                else None
                            )

                            start = (
                                datetime.datetime.fromisoformat(start_date).strftime(
                                    "%Y-%m-%d"
                                )
                                if start_date
                                else None
                            )

                            end = (
                                datetime.datetime.fromisoformat(end_date).strftime(
                                    "%Y-%m-%d"
                                )
                                if end_date
                                else None
                            )

                            dating = Dating.objects.create(
                                photo=photo,
                                start=start or end,
                                end=start or end,
                                raw=f"{raw_start}-{raw_end}"
                                if start and end
                                else start and f"{raw_start}" or end and f"-{raw_end}",
                                start_accuracy=start_accuracy,
                                end_accuracy=end_accuracy,
                                start_approximate=start_accuracy != Dating.DAY,
                                end_approximate=end_accuracy != Dating.DAY,
                                comment="Data from FOTIS / Andmed FOTIS-est",
                            )

                            photo.dating_count = 1
                            photo.first_dating = dating.created
                            photo.latest_dating = dating.created
                            photo.light_save(
                                update_fields=[
                                    "dating_count",
                                    "latest_dating",
                                    "dating_count",
                                ]
                            )

                        context["photos"][k]["success"] = True
                        all_curating_points.append(points_for_curating)
                except UnsafeRemoteUrl:
                    context["photos"][k] = {
                        "error": _("Image URL is not allowed: %(url)s")
                        % {"url": upload_form.cleaned_data["imageUrl"]},
                        "success": False,
                    }
                except RemoteImageUnavailable:
                    logger.warning(
                        "Curator image download failed: %s",
                        upload_form.cleaned_data["imageUrl"],
                        exc_info=True,
                    )
                    context["photos"][k] = {
                        "error": _(
                            "The image could not be downloaded from the source archive: %(url)s"
                        )
                        % {"url": upload_form.cleaned_data["imageUrl"]},
                        "success": False,
                    }
                except Exception as e:
                    ApplicationException.objects.create(
                        exception=traceback.format_exc()
                    )
                    if photo_path:
                        os.remove(photo_path)

                    context["photos"][k] = {
                        "error": _(
                            "Error uploading file: %s (%s)"
                            % (e, upload_form.cleaned_data["imageUrl"])
                        )
                    }

                    raise e

    if general_albums:
        for ga in general_albums:
            requests.post(
                f"https://graph.facebook.com/v7.0/?id={game_url}?album={ga.id!s}&scrape=true"
            )

    for cp in all_curating_points:
        total_points_for_curating += cp.points

    context["total_points_for_curating"] = total_points_for_curating
    if general_albums.exists():
        for album in general_albums:
            album.save()

    return context
