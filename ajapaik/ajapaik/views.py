import json
import logging
import urllib
from time import time
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from django.conf import settings
from django.contrib.gis.geos import Point
from django.contrib.gis.measure import D
from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist
from django.db.models import F, Max, Min, Q, Sum
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import cache_control
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import condition
from haystack.inputs import AutoQuery
from haystack.query import SearchQuerySet
from PIL import Image, ImageFile
from rest_framework.renderers import JSONRenderer
from sorl.thumbnail import delete, get_thumbnail

from ajapaik.ajapaik.decorators import registered_api_login_required
from ajapaik.ajapaik.forms import (
    AddAlbumForm,
    AddAreaForm,
    AlbumInfoModalForm,
    AlbumSelectionFilteringForm,
    AlbumSelectionForm,
    CuratorWholeSetAlbumsSelectionForm,
    GalleryFilteringForm,
    GameNextPhotoForm,
    PhotoLikeForm,
    SelectionUploadForm,
)
from ajapaik.ajapaik.iiif_utils import (
    build_iiif_full_path,
    build_iiif_thumb_path,
    calculate_contained_size,
    x_accel_redirect_response,
)
from ajapaik.ajapaik.models import (
    Album,
    AlbumPhoto,
    Area,
    GeoTag,
    ImageSimilarity,
    Licence,
    MuisCollection,
    Photo,
    PhotoLike,
    Points,
)
from ajapaik.ajapaik.serializers import (
    AlbumPreviewSerializer,
    DatingSerializer,
    FrontpageAlbumSerializer,
    GalleryResultsSerializer,
    ImageSimilaritySerializer,
    PhotoDetailsSerializer,
    PhotoMiniSerializer,
    RephotoDetailsSerializer,
)
from ajapaik.ajapaik.stats_sql import AlbumStats
from ajapaik.ajapaik.user_middleware import is_bot_request
from ajapaik.ajapaik_face_recognition.models import FaceRecognitionRectangle
from ajapaik.utils import (
    calculate_thumbnail_size,
    calculate_thumbnail_size_max_height,
    get_etag,
    last_modified,
)

from .gallery_service import get_filtered_data_for_gallery
from .utils import get_pagination_parameters, is_ajax

log = logging.getLogger(__name__)

Image.MAX_IMAGE_PIXELS = 933120000
ImageFile.LOAD_TRUNCATED_IMAGES = True
PHOTO_FILTERS = [
    "film",
    "collections",
    "people",
    "backsides",
    "exteriors",
    "interiors",
    "portrait",
    "square",
    "landscape",
    "panoramic",
    "ground_viewpoint_elevation",
    "raised_viewpoint_elevation",
    "aerial_viewpoint_elevation",
    "no_geotags",
    "high_quality",
]


def image_thumb(
    request: HttpRequest,
    photo_id: int | None = None,
    thumb_size: int = 400,
    pseudo_slug: str | None = None,
) -> HttpResponse:
    thumb_size = 400 if thumb_size <= 400 else 1024

    p = (
        Photo.objects.filter(id=photo_id)
        .select_related("rephoto_of")
        .only(
            "id",
            "image",
            "rephoto_of_id",
            "height",
            "width",
            "flip",
            "invert",
            "rotated",
            "rephoto_of__id",
            "rephoto_of__width",
            "rephoto_of__height",
            "rephoto_of__image",
        )
        .first()
    )
    if p is None:
        raise Http404

    if getattr(settings, "IIIF_THUMBNAILS_ENABLED", False):
        return x_accel_redirect_response(
            build_iiif_thumb_path(
                p, thumb_size=thumb_size, original_photo=p.rephoto_of
            )
        )

    thumb_str = f"{thumb_size!s}x{thumb_size!s}"

    if p.rephoto_of_id:
        original_thumb = get_thumbnail(p.rephoto_of.image, thumb_str, upscale=False)
        thumb_str = f"{original_thumb.size[0]!s}x{original_thumb.size[1]!s}"
        # TODO: see if restricting Pillow version fixes this
        im = get_thumbnail(
            p.image, thumb_str, upscale=True, downscale=True, crop="center"
        )
    else:
        im = get_thumbnail(p.image, thumb_str, upscale=False)

    try:
        content = im.read()
    except OSError:
        delete(im)
        im = get_thumbnail(p.image, thumb_str, upscale=False)
        content = im.read()

    return get_image_thumb(request, f"{settings.MEDIA_ROOT}/{im.name}", content)


@condition(etag_func=get_etag, last_modified_func=last_modified)
@cache_control(must_revalidate=True)
def get_image_thumb(request, image, content):
    return HttpResponse(content, content_type="image/jpg")


@cache_control(max_age=604800)
def image_full(request, photo_id=None, pseudo_slug=None):
    p = get_object_or_404(
        Photo.objects.only("id", "image", "flip", "invert", "rotated"),
        id=photo_id,
    )
    if getattr(settings, "IIIF_THUMBNAILS_ENABLED", False):
        return x_accel_redirect_response(build_iiif_full_path(p))

    content = p.image.read()

    return HttpResponse(content, content_type="image/jpg")


def get_general_info_modal_content(request):
    cached_data = cache.get("general_info_modal_cache", None)

    if cached_data is None:
        photo_qs = Photo.objects.filter(rephoto_of__isnull=True)
        rephoto_qs = Photo.objects.filter(rephoto_of__isnull=False)
        geotags_qs = GeoTag.objects.filter()
        person_annotation_qs = FaceRecognitionRectangle.objects.filter(deleted=None)
        person_annotation_with_person_album_qs = person_annotation_qs.exclude(
            subject_consensus=None
        )
        person_annotation_with_subject_data_qs = person_annotation_qs.exclude(
            Q(gender=None) & Q(age=None)
        )
        cached_data = {
            "photos_count": photo_qs.count(),
            "contributing_users_count": geotags_qs.distinct("user").count(),
            "photos_geotagged_count": photo_qs.filter(
                lat__isnull=False, lon__isnull=False
            ).count(),
            "rephotos_count": rephoto_qs.count(),
            "rephotographing_users_count": rephoto_qs.order_by("user")
            .distinct("user")
            .count(),
            "photos_with_rephotos_count": rephoto_qs.order_by("rephoto_of_id")
            .distinct("rephoto_of_id")
            .count(),
            "person_annotation_count": person_annotation_qs.count(),
            "person_annotation_count_with_person_album": person_annotation_with_person_album_qs.count(),
            "person_annotation_count_with_subject_data": person_annotation_with_subject_data_qs.count(),
        }
        cache.set(
            "general_info_modal_cache",
            cached_data,
            settings.GENERAL_INFO_MODAL_CACHE_TTL,
        )
    context = {
        "user": request.user,
        "total_photo_count": cached_data["photos_count"],
        "contributing_users": cached_data["contributing_users_count"],
        "total_photos_tagged": cached_data["photos_geotagged_count"],
        "rephoto_count": cached_data["rephotos_count"],
        "rephotographing_users": cached_data["rephotographing_users_count"],
        "rephotographed_photo_count": cached_data["photos_with_rephotos_count"],
        "person_annotation_count": cached_data["person_annotation_count"],
        "person_annotation_count_with_person_album": cached_data[
            "person_annotation_count_with_person_album"
        ],
        "person_annotation_count_with_subject_data": cached_data[
            "person_annotation_count_with_subject_data"
        ],
    }

    return render(request, "info/_general_info_modal_content.html", context)


# 2022-11-02 faster rewrite of get_album_info_modal_content() query
# number of rephoto_user_count and geotagging_user_count is 1 smaller
# than old because different way to handle NULL:s


def get_album_info_modal_content(request):
    starttime = time()

    profile = request.get_user().profile
    form = AlbumInfoModalForm(request.GET)
    if form.is_valid():
        album = form.cleaned_data["album"]
        context = {
            "album": album,
            "link_to_map": form.cleaned_data["linkToMap"],
            "link_to_game": form.cleaned_data["linkToGame"],
            "link_to_gallery": form.cleaned_data["linkToGallery"],
            "fb_share_game": form.cleaned_data["fbShareGame"],
            "fb_share_map": form.cleaned_data["fbShareMap"],
            "fb_share_gallery": form.cleaned_data["fbShareGallery"],
            "total_photo_count": album.photo_count_with_subalbums or 0,
            "geotagged_photo_count": album.geotagged_photo_count_with_subalbums,
        }

        subalbums = [album.id]
        for sa in album.subalbums.filter(atype__in=[Album.CURATED, Album.PERSON]):
            subalbums.append(sa.id)

        rephotostats = AlbumStats.get_rephoto_stats_sql(subalbums, profile.pk)

        context["user_geotagged_photo_count"] = (
            AlbumStats.get_user_geotagged_photo_count_sql(subalbums, profile.pk)
        )
        context["geotagging_user_count"] = AlbumStats.get_geotagging_user_count_sql(
            subalbums
        )
        context["rephoto_count"] = rephotostats["rephoto_count"]
        context["rephoto_user_count"] = rephotostats["rephoto_user_count"]
        context["rephotographed_photo_count"] = rephotostats[
            "rephotographed_photo_count"
        ]
        context["user_rephoto_count"] = rephotostats["user_rephoto_count"]
        context["user_rephotographed_photo_count"] = rephotostats[
            "user_rephotographed_photo_count"
        ]
        context["user_made_all_rephotos"] = rephotostats["user_made_all_rephotos"]
        context["similar_photo_count"] = album.similar_photo_count_with_subalbums
        context["confirmed_similar_photo_count"] = (
            album.confirmed_similar_photo_count_with_subalbums
        )
        context["album_curators"] = AlbumStats.get_album_curators_sql([album.id])

        if album.lat and album.lon:
            ref_location = Point(x=album.lon, y=album.lat, srid=4326)
            context["nearby_albums"] = Album.objects.filter(
                geography__dwithin=(ref_location, D(m=5000)),
                is_public=True,
                atype=Album.CURATED,
                id__ne=album.id,
            ).order_by("?")[:3]

        album_id_str = str(album.id)
        context["share_game_link"] = (
            f"{request.build_absolute_uri(reverse('game'))}?album={album_id_str}"
        )
        context["share_map_link"] = (
            f"{request.build_absolute_uri(reverse('map'))}?album={album_id_str}"
        )
        context["share_gallery_link"] = (
            f"{request.build_absolute_uri(reverse('frontpage'))}?album={album_id_str}"
        )
        context["execution_time"] = starttime - time()

        return render(request, "info/_info_modal_content.html", context)

    return HttpResponse("Error")


def _get_album_choices(qs=None, start=None, end=None):
    # TODO: Sort out
    if qs is None:
        albums = (
            Album.objects.filter(is_public=True)
            .select_related("cover_photo")
            .order_by("-created")[start:end]
        )
    else:
        albums = qs.select_related("cover_photo").order_by("-created")[start:end]

    for a in albums:
        if a.cover_photo:
            a.cover_photo_width, a.cover_photo_height = calculate_thumbnail_size(
                a.cover_photo.width, a.cover_photo.height, 400
            )
        else:
            a.cover_photo_width, a.cover_photo_height = 400, 300

    return albums


def fetch_stream(request):
    profile = request.get_user().profile
    form = GameNextPhotoForm(request.GET)
    data = {"photo": None, "userSeenAll": False, "nothingMoreToShow": False}
    if form.is_valid():
        qs = Photo.objects.filter(rephoto_of__isnull=True)
        form_area = form.cleaned_data["area"]
        form_album = form.cleaned_data["album"]
        form_photo = form.cleaned_data["photo"]
        # TODO: Correct implementation
        if form_photo:
            form_photo.user_already_confirmed = False
            last_confirm_geotag_by_this_user_for_photo = (
                form_photo.geotags.filter(user_id=profile.id, type=GeoTag.CONFIRMATION)
                .order_by("-created")
                .first()
            )
            if last_confirm_geotag_by_this_user_for_photo and (
                form_photo.lat == last_confirm_geotag_by_this_user_for_photo.lat
                and form_photo.lon == last_confirm_geotag_by_this_user_for_photo.lon
            ):
                form_photo.user_already_confirmed = True
            form_photo.user_already_geotagged = form_photo.geotags.filter(
                user_id=profile.id
            ).exists()
            form_photo.user_likes = PhotoLike.objects.filter(
                profile=profile, photo=form_photo, level=1
            ).exists()
            form_photo.user_loves = PhotoLike.objects.filter(
                profile=profile, photo=form_photo, level=2
            ).exists()
            form_photo.user_like_count = (
                PhotoLike.objects.filter(photo=form_photo).distinct("profile").count()
            )
            data = {
                "photo": Photo.get_game_json_format_photo(form_photo),
                "userSeenAll": False,
                "nothingMoreToShow": False,
            }
        else:
            if form_album:
                # TODO: Could be done later where we're frying our brains with nextPhoto logic anyway
                photos_ids_in_album = list(
                    form_album.photos.values_list("id", flat=True)
                )
                subalbums = form_album.subalbums.exclude(atype=Album.AUTO)
                for sa in subalbums:
                    photos_ids_in_subalbum = list(
                        sa.photos.values_list("id", flat=True)
                    )
                    photos_ids_in_album += photos_ids_in_subalbum
                qs = qs.filter(pk__in=photos_ids_in_album)
            elif form_area:
                qs = qs.filter(area=form_area)
            # FIXME: Ugly
            try:
                response = Photo.get_next_photo_to_geotag(qs, request)
                data = {
                    "photo": response[0],
                    "userSeenAll": response[1],
                    "nothingMoreToShow": response[2],
                }
            except IndexError:
                pass

    return HttpResponse(json.dumps(data), content_type="application/json")


def _get_gallery_view_name(rephoto_author: str | None, album: str | None):
    if rephoto_author:
        return f"{rephoto_author} - rephotos"

    return album or ""


def _parse_last_location_cookie(
    cookie_value: str | None,
) -> tuple[float, float, float] | None:
    if not cookie_value:
        return None
    try:
        parts = unquote(cookie_value).split(",")
        if len(parts) < 2:
            return None
        c_lat = float(parts[0])
        c_lon = float(parts[1])
        c_time = float(parts[2]) if len(parts) >= 3 else 0.0
    except (ValueError, TypeError):
        return None
    if not (-90 <= c_lat <= 90 and -180 <= c_lon <= 180):
        return None
    age_seconds = (time() * 1000 - c_time) / 1000 if c_time > 0 else 0.0
    return c_lat, c_lon, age_seconds


def frontpage(request):
    profile = request.get_user().profile
    form = GalleryFilteringForm(request.GET)

    if not form.is_valid():
        return JsonResponse({"error": "Invalid query parameters"}, status=400)

    is_rephoto_mode = request.GET.get("mode") == "rephoto"
    if is_rephoto_mode and not form.cleaned_data.get("order1"):
        form.cleaned_data["order1"] = "closest"

    cached_lat = None
    cached_lon = None
    cached_location_age = None
    if (form.cleaned_data.get("order1") == "closest" or is_rephoto_mode) and (
        not form.cleaned_data.get("lat") or not form.cleaned_data.get("lon")
    ):
        parsed_loc = _parse_last_location_cookie(request.COOKIES.get("ajp_last_loc"))
        if parsed_loc is not None:
            cached_lat, cached_lon, cached_location_age = parsed_loc
            form.cleaned_data["lat"] = cached_lat
            form.cleaned_data["lon"] = cached_lon

    show_photos = bool(
        request.GET.get("order1") or request.GET.get("album") or is_rephoto_mode
    )
    last_geotagged_photo = Photo.objects.order_by(
        F("latest_geotag").desc(nulls_last=True)
    ).first()

    base_context = {
        "is_frontpage": True,
        "hostname": f"{request.scheme}://{request.get_host()}",
        "ajapaik_facebook_link": settings.AJAPAIK_FACEBOOK_LINK,
        "user_has_likes": profile.likes.exists(),
        "user_has_rephotos": profile.photos.filter(rephoto_of__isnull=False).exists(),
        "show_photos": show_photos,
        "last_geotagged_photo_id": last_geotagged_photo.id
        if last_geotagged_photo
        else None,
        "cached_lat": cached_lat,
        "cached_lon": cached_lon,
        "cached_location_age": cached_location_age,
    }

    if not show_photos:
        return render(
            request,
            "common/frontpage.html",
            {**base_context, "page": request.GET.get("page") or 1},
        )

    data = get_filtered_data_for_gallery(profile, form.cleaned_data)
    # Using "nulls last" here as it uses the same index
    # which is already used in _get_filtered_data_for_frontpage()
    highlight_filter_icon = (data.order2 != "added" or data.order3 == "reverse") or any(
        filter in request.GET for filter in PHOTO_FILTERS
    )

    context = {
        **base_context,
        "highlight_filter_icon": highlight_filter_icon,
        "title": _get_gallery_view_name(
            data.rephoto_album_author.name if data.rephoto_album_author else None,
            data.album.name if data.album else None,
        ),
        "order1": data.order1,
        "order2": data.order2,
        "order3": data.order3,
        "my_likes_only": data.my_likes_only,
        "rephotos_by": data.rephoto_album_author.id
        if data.rephoto_album_author
        else None,
        "rephotos_by_name": data.rephoto_album_author.name
        if data.rephoto_album_author
        else None,
        "photos_with_comments": data.photos_with_comments,
        "photos_with_rephotos": data.photos_with_rephotos,
        "page": data.page,
        "album": AlbumPreviewSerializer(data.album).data if data.album else None,
    }

    return render(request, "common/frontpage.html", context)


def frontpage_async_data(request):
    profile = request.get_user().profile
    form = GalleryFilteringForm(request.GET)

    if not form.is_valid():
        return JsonResponse({"error": "Invalid query parameters"}, status=400)

    if form.cleaned_data.get("order1") == "closest" and (
        not form.cleaned_data.get("lat") or not form.cleaned_data.get("lon")
    ):
        parsed_loc = _parse_last_location_cookie(request.COOKIES.get("ajp_last_loc"))
        if parsed_loc is not None:
            form.cleaned_data["lat"], form.cleaned_data["lon"], _ = parsed_loc

    data = get_filtered_data_for_gallery(profile, form.cleaned_data)
    output = GalleryResultsSerializer(data, context={"request": request}).data

    return JsonResponse(output)


def frontpage_async_albums(request):
    form = AlbumSelectionFilteringForm(request.GET)
    context = {}
    if form.is_valid():
        page = form.cleaned_data["page"]
        if page is None:
            page = 1
        page_size = settings.FRONTPAGE_DEFAULT_ALBUM_PAGE_SIZE

        albums = Album.objects
        if form.cleaned_data["people"]:
            albums = albums.filter(cover_photo__isnull=False, atype=Album.PERSON)
        if form.cleaned_data["collections"]:
            albums = albums.filter(
                atype=Album.COLLECTION, cover_photo__isnull=False, is_public=True
            )
        if form.cleaned_data["film"]:
            albums = albums.filter(
                is_film_still_album=True, cover_photo__isnull=False, is_public=True
            )
        if albums == Album.objects:
            albums = albums.exclude(atype__in=[Album.AUTO, Album.FAVORITES]).filter(
                cover_photo__isnull=False, is_public=True
            )
        q = form.cleaned_data["q"]
        if q:
            sqs = SearchQuerySet().models(Album).filter(content=AutoQuery(q))
            albums = albums.filter(pk__in=[r.pk for r in sqs])
        total = albums.count()

        start, end, max_page, page = get_pagination_parameters(page, total, page_size)

        albums = _get_album_choices(albums, start, end)
        serializer = FrontpageAlbumSerializer(albums, many=True)
        context = {
            "start": start,
            "end": end,
            "total": total,
            "max_page": max_page,
            "page": page,
            "albums": serializer.data,
        }

    return HttpResponse(json.dumps(context), content_type="application/json")


@ensure_csrf_cookie
def photo_selection(request):
    # Retrieve and normalize the current selection to a set of integers
    photo_ids_set = set()
    if selection := request.session.get("photo_selection"):
        for pid in selection:
            try:
                photo_ids_set.add(int(pid))
            except (ValueError, TypeError):
                continue

    if request.method == "POST":
        if "selection" in request.POST:
            try:
                ids_to_toggle = json.loads(request.POST["selection"])
                action = request.POST.get("action")
                for photo_id in ids_to_toggle:
                    try:
                        pid = int(photo_id)
                        if action == "add":
                            photo_ids_set.add(pid)
                        elif action == "remove":
                            photo_ids_set.discard(pid)
                        else:  # toggle
                            if pid in photo_ids_set:
                                photo_ids_set.remove(pid)
                            else:
                                photo_ids_set.add(pid)
                    except (ValueError, TypeError):
                        continue
            except (ValueError, TypeError, json.JSONDecodeError):
                pass
        elif "photo_id" in request.POST:
            try:
                pid = int(request.POST["photo_id"])
                action = request.POST.get("action")
                if action == "add":
                    photo_ids_set.add(pid)
                elif action == "remove":
                    photo_ids_set.discard(pid)
                else:  # toggle
                    if pid in photo_ids_set:
                        photo_ids_set.remove(pid)
                    else:
                        photo_ids_set.add(pid)
            except (ValueError, TypeError):
                pass

        if "clear" in request.POST:
            photo_ids_set = set()

        # Update session with sorted list of ints
        new_selection = sorted(list(photo_ids_set))
        request.session["photo_selection"] = new_selection
        request.session["photo_selection_ts"] = int(time() * 1000)
        request.session.modified = True

    # Final normalization before return (redundant but safe)
    current_selection = sorted(list(photo_ids_set))
    return HttpResponse(
        json.dumps(
            {
                "photo_selection": current_selection,
                "ts": request.session.get("photo_selection_ts", 0),
            }
        ),
        content_type="application/json",
    )


def list_photo_selection(request):
    photo_ids = [int(pid) for pid in Photo.photo_ids_from_session(request)]
    at_least_one_photo_has_location = False
    count_with_location = 0
    whole_set_albums_selection_form = CuratorWholeSetAlbumsSelectionForm()

    photos_qs = Photo.objects.filter(pk__in=photo_ids)
    photos = []
    for p in photos_qs:
        if p.lat and p.lon:
            at_least_one_photo_has_location = True
            count_with_location += 1
        p.width, p.height = calculate_thumbnail_size_max_height(p.width, p.height, 300)
        photos.append(p)

    context = {
        "is_selection": True,
        "photos": photos,
        "at_least_one_photo_has_location": at_least_one_photo_has_location,
        "count_with_location": count_with_location,
        "whole_set_albums_selection_form": whole_set_albums_selection_form,
        "selection_ts": request.session.get("photo_selection_ts", 0),
    }

    return render(request, "photo/selection/photo_selection.html", context)


def upload_photo_selection(request):
    form = SelectionUploadForm(request.POST)
    context = {"ajapaik_facebook_link": settings.AJAPAIK_FACEBOOK_LINK, "error": False}
    profile = request.get_user().profile
    if form.is_valid() and profile.is_legit():
        albums = Album.objects.filter(id__in=request.POST.getlist("albums"))
        photo_ids = json.loads(form.cleaned_data["selection"])

        if not albums.exists():
            context["error"] = _("Cannot upload to these albums")

        album_photos = []
        points = []
        for a in albums:
            for pid in photo_ids:
                try:
                    p = Photo.objects.get(pk=pid)
                    existing_link = AlbumPhoto.objects.filter(
                        album=a, photo_id=pid
                    ).first()
                    if not existing_link:
                        album_photos.append(
                            AlbumPhoto(
                                photo=p,
                                album=a,
                                profile=profile,
                                type=AlbumPhoto.RECURATED,
                            )
                        )
                        points.append(
                            Points(
                                user=profile,
                                action=Points.PHOTO_RECURATION,
                                photo_id=pid,
                                points=30,
                                album=a,
                                created=timezone.now(),
                            )
                        )
                except:  # noqa
                    pass
                if a.cover_photo is None and p is not None:
                    a.cover_photo = p

        AlbumPhoto.objects.bulk_create(album_photos)
        Points.objects.bulk_create(points)

        for a in albums:
            a.set_calculated_fields()
            a.light_save()

        profile.set_calculated_fields()
        profile.save()
        context["message"] = _("Recuration successful")

        if len(photo_ids) == 1:
            photo_obj = Photo.objects.get(pk=photo_ids[0])
            context["albums"] = []
            for ap in photo_obj.albumphoto.filter(album__atype=Album.CURATED):
                context["albums"].append({"id": ap.album.id, "name": ap.album.name})
    else:
        context["error"] = _("Faulty data submitted")

    return HttpResponse(json.dumps(context), content_type="application/json")


# FIXME: This should either be used more or not at all
def _make_fullscreen(p):
    if p and p.image:
        return {"url": p.image.url, "size": [p.image.width, p.image.height]}


def _get_photo_display_thumb_size(photo_obj):
    if getattr(settings, "IIIF_THUMBNAILS_ENABLED", False):
        return calculate_contained_size(photo_obj.width, photo_obj.height, 1024)
    return get_thumbnail(photo_obj.image, "1024x1024").size


def _should_record_photo_view(request: HttpRequest) -> bool:
    """Return True when a photo view should update view_count/session state.

    Skips known crawlers/bots and cookieless unauthenticated requests so that
    public GET traffic from bots does not mint django_session rows or write
    UPDATE project_photo on every hit.
    """
    return not is_bot_request(request) and bool(
        request.user.is_authenticated or request.session.session_key
    )


@ensure_csrf_cookie
def photo_slug(request, photo_id=None, pseudo_slug=None):
    # Because of some bad design decisions, we have a URL /photo, let's just give a last photo
    if photo_id is None:
        photo_id = Photo.objects.last().pk
    # TODO: Should replace slug with correct one, many thing to keep in mind though:
    #  Google indexing, Facebook shares, comments, likes etc.
    profile = request.get_user().profile
    photo_obj = get_object_or_404(Photo, id=photo_id)

    user_has_likes = profile.likes.exists()
    user_has_rephotos = profile.photos.filter(rephoto_of__isnull=False).exists()

    # switch places if rephoto url
    rephoto = None
    first_rephoto = None
    if hasattr(photo_obj, "rephoto_of") and photo_obj.rephoto_of is not None:
        rephoto = photo_obj
        photo_obj = photo_obj.rephoto_of
    elif request.GET.get("rephoto"):
        rephoto_cand = Photo.objects.filter(
            id=request.GET.get("rephoto"), rephoto_of=photo_obj
        ).first()
        if rephoto_cand:
            rephoto = rephoto_cand

    geotag_count = 0
    azimuth_count = 0
    original_thumb_size = None
    first_geotaggers = []
    if photo_obj:
        original_thumb_size = _get_photo_display_thumb_size(photo_obj)
        geotags = (
            GeoTag.objects.filter(photo_id=photo_obj.id)
            .distinct("user_id")
            .order_by("user_id", "-created")
        )
        geotag_count = geotags.count()
        if geotag_count > 0:
            correct_geotags_from_authenticated_users = geotags.exclude(
                user__pk=profile.user_id
            ).filter(
                Q(
                    user__first_name__isnull=False,
                    user__last_name__isnull=False,
                    is_correct=True,
                )
            )[:3]
            if correct_geotags_from_authenticated_users.exists():
                for each in correct_geotags_from_authenticated_users:
                    first_geotaggers.append(
                        [each.user.get_display_name, each.lat, each.lon, each.azimuth]
                    )
            first_geotaggers = json.dumps(first_geotaggers)
        azimuth_count = geotags.filter(azimuth__isnull=False).count()
        first_rephoto = photo_obj.rephotos.all().first()

    if _should_record_photo_view(request):
        user_view_array = request.session.get("user_view_array", [])

        if photo_obj.id not in user_view_array:
            photo_obj.view_count += 1
            user_view_array.append(photo_obj.id)
            request.session["user_view_array"] = user_view_array

        now = timezone.now()
        if not photo_obj.first_view:
            photo_obj.first_view = now

        photo_obj.latest_view = now
        photo_obj.light_save(
            update_fields=["view_count", "first_view", "latest_view"]
        )
        request.session.modified = True

    is_frontpage = False
    is_mapview = False
    is_selection = False
    if is_ajax(request) or pseudo_slug == "modal":
        template = "photo/_photo_modal.html"
        if request.GET.get("isFrontpage"):
            is_frontpage = True
        if request.GET.get("isMapview"):
            is_mapview = True
        if request.GET.get("isSelection"):
            is_selection = True
    else:
        template = "photo/photo_view.html"

    albums = photo_obj.albums.filter(atype=Album.CURATED).prefetch_related(
        "subalbum_of"
    )
    full_album_id_list = list(albums.values_list("id", flat=True))

    for each in albums:
        if each.subalbum_of:
            current_parent = each.subalbum_of

            while current_parent:
                full_album_id_list.append(current_parent.id)
                current_parent = current_parent.subalbum_of

    albums = Album.objects.filter(pk__in=full_album_id_list, atype=Album.CURATED)
    for a in albums:
        first_albumphoto = AlbumPhoto.objects.filter(
            photo_id=photo_obj.id, album=a
        ).first()
        if first_albumphoto:
            a.this_photo_curator = first_albumphoto.profile

    album = albums.first()
    next_photo = None
    previous_photo = None

    if album:
        album_selection_form = AlbumSelectionForm({"album": album.id})
        if not is_ajax(request):
            next_photo_id = AlbumPhoto.objects.filter(
                photo_id__gt=photo_obj.pk, album=album.id
            ).aggregate(min_id=Min("photo_id"))["min_id"]
            if next_photo_id:
                # AlbumPhotos can return something which is filtered out by our custom manager, don't use .get() here.
                next_photo = Photo.objects.filter(pk=next_photo_id).first()

            previous_photo_id = AlbumPhoto.objects.filter(
                photo_id__lt=photo_obj.pk, album=album.id
            ).aggregate(max_id=Max("photo_id"))["max_id"]
            if previous_photo_id:
                # AlbumPhotos can return something which is filtered out by our custom manager, don't use .get() here.
                previous_photo = Photo.objects.filter(pk=previous_photo_id).first()
    else:
        album_selection_form = AlbumSelectionForm(
            initial={
                "album": Album.objects.filter(is_public=True)
                .order_by("-created")
                .first()
            }
        )
        if not is_ajax(request):
            next_photo_id = Photo.objects.filter(pk__gt=photo_obj.pk).aggregate(
                min_id=Min("id")
            )["min_id"]
            if next_photo_id:
                # AlbumPhotos can return something which is filtered out by our custom manager, don't use .get() here.
                next_photo = Photo.objects.filter(pk=next_photo_id).first()

            previous_photo_id = Photo.objects.filter(pk__lt=photo_obj.pk).aggregate(
                max_id=Max("id")
            )["max_id"]
            if previous_photo_id:
                # AlbumPhotos can return something which is filtered out by our custom manager, don't use .get() here.
                previous_photo = Photo.objects.filter(pk=previous_photo_id).first()

    rephoto_fullscreen = None
    if first_rephoto is not None:
        rephoto_fullscreen = _make_fullscreen(first_rephoto)

    user_confirmed_this_location = "false"
    user_has_geotagged = GeoTag.objects.filter(photo=photo_obj, user=profile).exists()
    if user_has_geotagged:
        user_has_geotagged = "true"
    else:
        user_has_geotagged = "false"
    last_user_confirm_geotag_for_this_photo = (
        GeoTag.objects.filter(type=GeoTag.CONFIRMATION, photo=photo_obj, user=profile)
        .order_by("-created")
        .first()
    )
    if last_user_confirm_geotag_for_this_photo:
        if (
            last_user_confirm_geotag_for_this_photo.lat == photo_obj.lat
            and last_user_confirm_geotag_for_this_photo.lon == photo_obj.lon
        ):
            user_confirmed_this_location = "true"

    previous_datings = photo_obj.datings.order_by("created").prefetch_related(
        "confirmations"
    )
    for each in previous_datings:
        each.this_user_has_confirmed = each.confirmations.filter(
            profile=profile
        ).exists()
    serialized_datings = DatingSerializer(previous_datings, many=True).data

    strings = []
    if photo_obj.source:
        strings = [photo_obj.source.description, photo_obj.source_key]
    desc = " ".join(filter(None, strings))

    next_similar_photo = photo_obj

    if next_photo:
        next_similar_photo = next_photo

    compare_photos_url = request.build_absolute_uri(
        reverse("compare-photos", args=(photo_obj.id, next_similar_photo.id))
    )
    image_similarities = ImageSimilarity.objects.filter(
        from_photo_id=photo_obj.id
    ).exclude(similarity_type=0)
    if image_similarities.exists():
        compare_photos_url = request.build_absolute_uri(
            reverse(
                "compare-photos",
                args=(photo_obj.id, image_similarities.first().to_photo_id),
            )
        )

    people = [x.name for x in photo_obj.people]
    similar_photos = (
        ImageSimilarity.objects.filter(from_photo=photo_obj.id)
        .exclude(similarity_type=0)
        .select_related("to_photo")
    )

    similar_fullscreen = None
    if similar_photo := similar_photos.first():
        similar_fullscreen = _make_fullscreen(similar_photo.to_photo)

    whole_set_albums_selection_form = CuratorWholeSetAlbumsSelectionForm()

    photo_data = PhotoDetailsSerializer(photo_obj, context={"request": request}).data
    if not photo_data["display_text"]:
        title = "Unknown photo"
    else:
        title = " ".join(photo_data["display_text"].split(" ")[:5])[:50]

    if photo_data["author"]:
        title += f" – {photo_data['author']}"

    context = {
        "rephotos": RephotoDetailsSerializer(
            photo_obj.rephotos.all(), many=True, context={"request": request}
        ).data,
        "photo": PhotoDetailsSerializer(photo_obj, context={"request": request}).data,
        "photo_obj": photo_obj,
        "similarities": ImageSimilaritySerializer(similar_photos, many=True).data,
        "previous_datings": JSONRenderer().render(serialized_datings).decode("utf-8"),
        "datings_count": previous_datings.count(),
        "original_thumb_size": original_thumb_size,
        "user_confirmed_this_location": user_confirmed_this_location,
        "user_has_geotagged": user_has_geotagged,
        "fb_url": request.build_absolute_uri(reverse("photo", args=(photo_obj.id,))),
        "licence": Licence.objects.get(id=17),  # CC BY 4.0
        "area": photo_obj.area,
        "album": AlbumPreviewSerializer(album).data if album else None,
        "albums": AlbumPreviewSerializer(albums, many=True).data,
        "collection_albums": AlbumPreviewSerializer(
            photo_obj.albums.filter(atype=Album.COLLECTION).distinct(), many=True
        ).data,
        "is_frontpage": is_frontpage,
        "is_mapview": is_mapview,
        "is_selection": is_selection,
        "album_selection_form": album_selection_form,
        "geotag_count": geotag_count,
        "azimuth_count": azimuth_count,
        "fullscreen": _make_fullscreen(photo_obj),
        "rephoto_fullscreen": rephoto_fullscreen,
        "similar_fullscreen": similar_fullscreen,
        "title": title,
        "description": desc,
        "rephoto": RephotoDetailsSerializer(rephoto).data if rephoto else None,
        "hostname": f"{request.scheme}://{request.get_host()}",
        "first_geotaggers": first_geotaggers,
        "is_photoview": True,
        "ajapaik_facebook_link": settings.AJAPAIK_FACEBOOK_LINK,
        "user_has_likes": user_has_likes,
        "user_has_rephotos": user_has_rephotos,
        "next_photo": PhotoMiniSerializer(next_photo).data if next_photo else None,
        "previous_photo": PhotoMiniSerializer(previous_photo).data
        if previous_photo
        else None,
        "confirmed_similar_photo_count": similar_photos.filter(confirmed=True).count(),
        "compare_photos_url": compare_photos_url,
        "reverse_side": photo_obj.back_of or photo_obj.front_of,
        "is_photo_modal": is_ajax(request),
        # TODO: Needs more data than just the names
        "people": people,
        "whole_set_albums_selection_form": whole_set_albums_selection_form,
        "seconds": (photo_obj.video_timestamp or 0) / 1000,
        "photo_share_url": photo_obj.absolute_url
        if not rephoto
        else rephoto.absolute_url,
    }

    return render(request, template, context)


@registered_api_login_required
def public_add_album(request):
    # FIXME: ModelForm
    add_album_form = AddAlbumForm(request.POST)
    if add_album_form.is_valid():
        user_profile = request.get_user().profile
        name = add_album_form.cleaned_data["name"]
        description = add_album_form.cleaned_data["description"]
        if user_profile:
            new_album = Album(
                name=name,
                description=description,
                atype=Album.COLLECTION,
                profile=user_profile,
                is_public=False,
            )
            new_album.save()
            selectable_albums = Album.objects.filter(
                Q(atype=Album.FRONTPAGE) | Q(profile=user_profile)
            )
            selectable_albums = [
                {"id": x.id, "name": x.name} for x in selectable_albums
            ]
            return HttpResponse(
                json.dumps(selectable_albums), content_type="application/json"
            )
    return HttpResponse(
        json.dumps("Error"), content_type="application/json", status=400
    )


@registered_api_login_required
def public_add_area(request):
    add_area_form = AddAreaForm(request.POST)
    # TODO: Better duplicate handling
    if add_area_form.is_valid():
        try:
            Area.objects.get(name=add_area_form.cleaned_data["name"])
        except ObjectDoesNotExist:
            user_profile = request.get_user().profile
            name = add_area_form.cleaned_data["name"]
            lat = add_area_form.cleaned_data["lat"]
            lon = add_area_form.cleaned_data["lon"]
            if user_profile:
                new_area = Area(name=name, lat=lat, lon=lon)
                new_area.save()
                selectable_areas = Area.objects.order_by("name").all()
                selectable_areas = [
                    {"id": x.id, "name": x.name} for x in selectable_areas
                ]
                return HttpResponse(
                    json.dumps(selectable_areas), content_type="application/json"
                )
    return HttpResponse(
        json.dumps("Error"), content_type="application/json", status=400
    )


@registered_api_login_required
def update_like_state(request):
    profile = request.get_user().profile
    form = PhotoLikeForm(request.POST)
    context = {}
    if form.is_valid() and profile:
        p = form.cleaned_data["photo"]
        like = PhotoLike.objects.filter(photo=p, profile=profile).first()
        if like:
            if like.level == 1:
                like.level = 2
                like.save()
                context["level"] = 2
            elif like.level == 2:
                like.delete()
                context["level"] = 0
                p.first_like = None
                p.latest_list = None
        else:
            like = PhotoLike(profile=profile, photo=p, level=1)
            like.save()
            context["level"] = 1
        like_sum = p.likes.aggregate(Sum("level"))["level__sum"]
        if not like_sum:
            like_sum = 0
        like_count = p.likes.distinct("profile").count()
        context["likeCount"] = like_count
        p.like_count = like_sum
        if like_count > 0:
            first_like = p.likes.order_by("created").first()
            latest_like = p.likes.order_by("-created").first()
            if first_like:
                p.first_like = first_like.created
            if latest_like:
                p.latest_like = latest_like.created
        else:
            p.first_like = None
            p.latest_like = None
        p.light_save()

    return HttpResponse(json.dumps(context), content_type="application/json")


def muis_import(request):
    user = request.user
    user_can_import = (
        not user.is_anonymous
        and user.profile.is_legit
        and user.groups.filter(name="csv_uploaders").exists()
    )
    if request.method == "GET":
        url = "https://www.muis.ee/OAIService/OAIService?verb=ListSets"
        url_response = urllib.request.urlopen(url)
        parser = ET.XMLParser(encoding="utf-8")
        tree = ET.fromstring(url_response.read(), parser=parser)
        ns = {"d": "http://www.openarchives.org/OAI/2.0/"}
        sets = tree.findall("d:ListSets/d:set", ns)
        for s in sets:
            name = s.find("d:setName", ns).text
            spec = s.find("d:setSpec", ns).text
            existing = MuisCollection.objects.filter(spec=spec).first()
            if existing is None:
                MuisCollection(name=name, spec=spec).save()
            elif existing.name != name:
                existing.name = name
                existing.save()
        collections = MuisCollection.objects.filter(blacklisted=False)
        return render(
            request,
            "muis-import.html",
            {"user_can_import": user_can_import, "collections": collections},
        )


def photo_upload_choice(request):
    user = request.user
    context = {
        "is_upload_choice": True,
        "ajapaik_facebook_link": settings.AJAPAIK_FACEBOOK_LINK,
        "user_can_import_from_csv": user.is_superuser
        and user.groups.filter(name="csv_uploaders").exists(),
        "user_can_import_from_muis": user.is_superuser
        and user.groups.filter(name="csv_uploaders").exists(),
    }

    return render(request, "photo/upload/photo_upload_choice.html", context)


def redirect_view(request, photo_id=-1, thumb_size=-1, pseudo_slug=""):
    path = request.path

    if path.find("/ajapaikaja/") == 0:
        request.path = request.path.replace("/ajapaikaja/", "/game/")
    elif path.find("/kaart/") == 0:
        request.path = request.path.replace("/kaart/", "/map/")
    elif path.find("/foto_thumb/") == 0:
        request.path = request.path.replace("/foto_thumb/", "/photo-thumb/")
    elif path.find("/foto_url/") == 0:
        request.path = request.path.replace("/foto_url/", "/photo-thumb/")
    elif path.find("/foto_large/") == 0:
        request.path = request.path.replace("/foto_large/", "/photo-full/")
    elif path.find("/photo-large/") == 0:
        request.path = request.path.replace("/photo-large/", "/photo-full/")
    elif path.find("/photo-url/") == 0:
        request.path = request.path.replace("/photo-url/", "/photo-thumb/")
    elif path.find("/foto/") == 0:
        request.path = request.path.replace("/foto/", "/photo/")
    else:
        request.path = "/"

    response = redirect(request.get_full_path(), permanent=True)
    return response


def redirect_view2(request, photo_id=-1, thumb_size=-1, pseudo_slug=""):
    path = request.path

    # Whenever we will use python3.10, we can use match statement here instead
    redirect_dict = {
        "ajapaikaja": "game",
        "kaart": "map",
        "foto_thumb": "photo-thumb",
        "foto_url": "photo-thumb",
        "foto_large": "photo-full",
        "photo-large": "photo-full",
        "photo-url": "photo-thumb",
    }
    match = False

    for old_path, new_path in redirect_dict.items():
        if path.find(f"/{old_path}/") == 0:
            request.path = request.path.replace(f"/{old_path}/", f"/{new_path}/")
            match = True

            break

    if not match:
        request.path = "/"

    response = redirect(request.get_full_path(), permanent=True)
    return response
