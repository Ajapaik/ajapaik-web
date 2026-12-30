import datetime
import json
import logging
import os
import ssl
import traceback
from urllib.request import build_opener

import requests
from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.exceptions import ObjectDoesNotExist
from django.core.files.base import ContentFile
from django.db.models import Count, F, Q
from django.db.transaction import atomic
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie
from haystack import connections
from PIL import Image, ImageOps
from rest_framework.renderers import JSONRenderer

from ajapaik.ajapaik.decorators import registered_api_login_required
from ajapaik.ajapaik.forms import (
    CuratorAlbumEditForm,
    CuratorPhotoUploadForm,
    CuratorWholeSetAlbumsSelectionForm,
)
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
    Source,
)
from ajapaik.ajapaik.serializers import (
    CuratorAlbumInfoSerializer,
    CuratorAlbumSelectionAlbumSerializer,
)
from ajapaik.ajapaik.utils import ImportBlacklistService, _join_2_json_objects
from ajapaik.ajapaik_curator.curator_drivers.common import CuratorSearchForm
from ajapaik.ajapaik_curator.curator_drivers.europeana import EuropeanaDriver
from ajapaik.ajapaik_curator.curator_drivers.finna import FinnaDriver
from ajapaik.ajapaik_curator.curator_drivers.flickr_commons import FlickrCommonsDriver
from ajapaik.ajapaik_curator.curator_drivers.fotis import FotisDriver
from ajapaik.ajapaik_curator.curator_drivers.valimimoodul import ValimimoodulDriver
from ajapaik.ajapaik_curator.curator_drivers.wikimediacommons import CommonsDriver
from ajapaik.ajapaik_curator.utils import _get_licence_name_from_url


@ensure_csrf_cookie
def curator(request: HttpRequest) -> HttpResponse:
    last_created_album = (
        Album.objects.filter(is_public=True).order_by("-created").first()
    )
    if last_created_album and last_created_album.photo_count_with_subalbums > 5:
        curator_random_image_ids = (
            AlbumPhoto.objects.filter(album_id=last_created_album.id)
            .order_by("?")
            .values_list("photo_id", flat=True)
        )
    else:
        curator_random_image_ids = AlbumPhoto.objects.order_by("?").values_list(
            "photo_id", flat=True
        )

    image_count = min(5, curator_random_image_ids.count())
    curator_random_images = Photo.objects.filter(pk__in=curator_random_image_ids)[
        :image_count
    ]
    context = {
        "description": _(
            "Search for old photos, add them to Ajapaik, "
            "determine their locations and share the resulting album!"
        ),
        "curator_random_images": curator_random_images,
        "hostname": f"{request.scheme}://{request.get_host()}",
        "is_curator": True,
        "CURATOR_FLICKR_ENABLED": settings.CURATOR_FLICKR_ENABLED,
        "CURATOR_EUROPEANA_ENABLED": settings.CURATOR_EUROPEANA_ENABLED,
        "ajapaik_facebook_link": settings.AJAPAIK_FACEBOOK_LINK,
        "whole_set_albums_selection_form": CuratorWholeSetAlbumsSelectionForm(),
    }

    return render(request, "curator/curator.html", context)


def curator_search(request):
    form = CuratorSearchForm(request.POST)
    response = json.dumps({})
    if form.is_valid():
        if (
            form.cleaned_data["useMUIS"]
            or form.cleaned_data["useMKA"]
            or form.cleaned_data["useDIGAR"]
            or form.cleaned_data["useETERA"]
            or form.cleaned_data["useUTLIB"]
        ):
            valimimoodul_driver = ValimimoodulDriver()

            if form.cleaned_data["ids"]:
                response = valimimoodul_driver.transform_response(
                    valimimoodul_driver.get_by_ids(form.cleaned_data["ids"]),
                    form.cleaned_data["filterExisting"],
                )

        else:
            valimimoodul_driver = None

        if form.cleaned_data["fullSearch"]:
            if valimimoodul_driver and not form.cleaned_data["ids"]:
                response = _join_2_json_objects(
                    response,
                    valimimoodul_driver.transform_response(
                        valimimoodul_driver.search(form.cleaned_data),
                        form.cleaned_data["filterExisting"],
                    ),
                )

            if form.cleaned_data["useFlickr"]:
                flickr_driver = FlickrCommonsDriver()
                response = _join_2_json_objects(
                    response,
                    flickr_driver.transform_response(
                        flickr_driver.search(form.cleaned_data),
                        form.cleaned_data["filterExisting"],
                    ),
                )

            if form.cleaned_data["useCommons"]:
                commons_driver = CommonsDriver()
                response = _join_2_json_objects(
                    response,
                    commons_driver.transform_response(
                        commons_driver.search(form.cleaned_data),
                        form.cleaned_data["filterExisting"],
                    ),
                )

            if form.cleaned_data["useEuropeana"]:
                europeana_driver = EuropeanaDriver()
                response = _join_2_json_objects(
                    response,
                    europeana_driver.transform_response(
                        europeana_driver.search(form.cleaned_data),
                        form.cleaned_data["filterExisting"],
                    ),
                )

            if form.cleaned_data["useFinna"]:
                finna_driver = FinnaDriver()
                response = _join_2_json_objects(
                    response,
                    finna_driver.transform_response(
                        finna_driver.search(form.cleaned_data),
                        form.cleaned_data["filterExisting"],
                        form.cleaned_data["driverPage"],
                    ),
                )

            if form.cleaned_data["useFotis"]:
                fotis_driver = FotisDriver()
                fotis_data = fotis_driver.search(form.cleaned_data)
                response = _join_2_json_objects(
                    response,
                    fotis_driver.transform_response(
                        fotis_data, form.cleaned_data["filterExisting"]
                    ),
                )

    return HttpResponse(response, content_type="application/json")


def _album_name_translation_fields() -> list[str]:
    return [
        field.name
        for field in Album._meta.concrete_fields
        if field.name == "name" or field.name.startswith("name_")
    ]


def _sync_parent_album_counts(
    old_parent: Album | None, new_parent: Album | None
) -> None:
    for parent in (old_parent, new_parent):
        if parent is not None:
            parent.set_calculated_fields()
            parent.light_save()


def _update_album_search_index(album: Album) -> None:
    try:
        connections["default"].get_unified_index().get_index(Album).update_object(album)
    except Exception:
        logging.getLogger(__name__).warning(
            "Failed to update Haystack search index for album %s",
            album.id,
            exc_info=True,
        )


def curator_my_album_list(request):
    user_profile = request.get_user().profile
    albums = (
        Album.objects.filter(
            Q(profile=user_profile, atype__in=[Album.CURATED, Album.PERSON])
        )
        .only("id", "photo_count_with_subalbums", *_album_name_translation_fields())
        .order_by("-created")
    )

    data = []
    for a in albums:
        data.append(
            {
                "id": a.id,
                "name": a.name,
                "photo_count": a.photo_count_with_subalbums,
            }
        )
    return HttpResponse(json.dumps(data), content_type="application/json")


def curator_import_list(request):
    user_profile = request.get_user().profile
    # Filter for AUTO albums created by this user and annotate count to avoid N+1 queries
    albums = (
        Album.objects.filter(profile=user_profile, atype=Album.AUTO)
        .annotate(photo_count_annotated=Count("albumphoto"))
        .only("id", "created", *_album_name_translation_fields())
        .order_by("-created")
    )

    data = []
    for album in albums:
        data.append(
            {
                "id": album.id,
                "name": album.name,
                "created": album.created.isoformat(),
                "photo_count": album.photo_count_annotated,
            }
        )

    return JsonResponse(data, safe=False)


def curator_selectable_albums(request):
    user_profile = request.get_user().profile
    serializer = CuratorAlbumSelectionAlbumSerializer(
        Album.objects.filter(
            ((Q(profile=user_profile) | Q(is_public=True)) & ~Q(atype=Album.AUTO))
            | (Q(open=True) & ~Q(atype=Album.AUTO))
        )
        .order_by("name")
        .all(),
        many=True,
    )

    return HttpResponse(
        JSONRenderer().render(serializer.data), content_type="application/json"
    )


def curator_get_album_info(request):
    album_id = request.POST.get("albumId") or None
    if album_id is not None:
        try:
            album = Album.objects.get(pk=album_id)
            serializer = CuratorAlbumInfoSerializer(album)
        except ObjectDoesNotExist:
            return HttpResponse("Album does not exist", status=404)
        return HttpResponse(
            JSONRenderer().render(serializer.data), content_type="application/json"
        )
    return HttpResponse("No album ID", status=500)


@registered_api_login_required
def curator_update_my_album(request):
    album_edit_form = CuratorAlbumEditForm(request.POST)
    is_valid = album_edit_form.is_valid()
    album_id = album_edit_form.cleaned_data.get("album_id") if is_valid else None
    user_profile = request.get_user().profile
    if not (is_valid and album_id and user_profile):
        return HttpResponse("Faulty data", status=500)

    try:
        album = Album.objects.select_related("subalbum_of").get(
            pk=album_id, profile=user_profile
        )
    except ObjectDoesNotExist:
        return HttpResponse("Album does not exist", status=404)

    old_parent = album.subalbum_of
    name_fields = _album_name_translation_fields()
    before_names = {field: getattr(album, field) for field in name_fields}

    album.name = album_edit_form.cleaned_data["name"]
    album.description = album_edit_form.cleaned_data["description"]
    album.open = album_edit_form.cleaned_data["open"]
    album.is_public = album_edit_form.cleaned_data["is_public"]

    changed_name_fields = [
        field for field in name_fields if getattr(album, field) != before_names[field]
    ]
    fields_to_update = list(
        dict.fromkeys(["name", *changed_name_fields, "description", "open", "is_public"])
    )

    if (
        album_edit_form.cleaned_data["areaLat"]
        and album_edit_form.cleaned_data["areaLng"]
    ):
        album.lat = album_edit_form.cleaned_data["areaLat"]
        album.lon = album_edit_form.cleaned_data["areaLng"]
        album.geography = Point(x=float(album.lon), y=float(album.lat), srid=4326)
        fields_to_update.extend(["lat", "lon", "geography"])

    parent_album_id = album_edit_form.cleaned_data["parent_album_id"]
    if parent_album_id:
        try:
            parent_album = Album.objects.exclude(id=album.id).get(
                Q(profile=user_profile, is_public=True, pk=parent_album_id)
                | Q(open=True, pk=parent_album_id)
            )
            album.subalbum_of = parent_album
        except ObjectDoesNotExist:
            return HttpResponse("Invalid parent album", status=500)
    else:
        album.subalbum_of = None
    fields_to_update.append("subalbum_of")

    # Use update_fields to avoid expensive set_calculated_fields() and recursive parent saves
    album.save(update_fields=fields_to_update)

    parent_changed = (old_parent.id if old_parent else None) != album.subalbum_of_id
    if parent_changed:
        _sync_parent_album_counts(old_parent, album.subalbum_of)

    _update_album_search_index(album)

    return JsonResponse(
        {
            "status": "OK",
            "id": album.id,
            "name": album.name,
            "photo_count": album.photo_count_with_subalbums,
            "parent_changed": parent_changed,
        }
    )


@registered_api_login_required
def curator_photo_upload_handler(request):
    profile = request.get_user().profile
    etera_token = request.POST.get("eteraToken")
    curator_album_selection_form = CuratorWholeSetAlbumsSelectionForm(request.POST)
    selection_json = request.POST.get("selection")
    source_id = None

    if selection_json:
        selection = json.loads(selection_json)
    else:
        selection = None

    context = {"photos": {}}

    if not selection or not profile or not curator_album_selection_form.is_valid():
        if not selection:
            error = _("Please add pictures to your album")
        else:
            error = _("Not enough data submitted")
        context = {"error": error}
        return HttpResponse(json.dumps(context), content_type="application/json")

    total_points_for_curating = 0
    general_albums = Album.objects.filter(id__in=request.POST.getlist("albums"))
    context["album_id"] = general_albums[0].pk if general_albums else None

    # 15 => unknown copyright
    unknown_licence = Licence.objects.get(pk=15)
    flickr_licence = Licence.objects.filter(
        url="https://www.flickr.com/commons/usage/"
    ).first()
    import_blacklist_service = ImportBlacklistService()

    # UGLY! WE should only create in ATOMIC blocks...
    auto_album_id = request.POST.get("autoAlbumId")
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
            return HttpResponse(json.dumps(context), content_type="application/json")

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
                                # Enable plain http and broken SSL
                                ssl._create_default_https_context = (
                                    ssl._create_unverified_context
                                )
                                opener = build_opener()
                                headers = [("User-Agent", settings.UA)]

                                if etera_token:
                                    headers.append(
                                        ("Authorization", f"Bearer {etera_token}")
                                    )
                                opener.addheaders = headers
                                img_response = opener.open(
                                    upload_form.cleaned_data["imageUrl"]
                                )
                                img_content = img_response.read()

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
        game_reverse = request.build_absolute_uri(reverse("game"))
        for ga in general_albums:
            requests.post(
                f"https://graph.facebook.com/v7.0/?id={game_reverse}?album={ga.id!s}&scrape=true"
            )

    for cp in all_curating_points:
        total_points_for_curating += cp.points

    context["total_points_for_curating"] = total_points_for_curating
    if general_albums.exists():
        for album in general_albums:
            album.save()

    return HttpResponse(json.dumps(context), content_type="application/json")
