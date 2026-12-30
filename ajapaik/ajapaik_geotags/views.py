import json
import operator

from django.conf import settings
from django.db.models import F
from django.http import HttpResponse
from django.shortcuts import render
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie

from ajapaik.ajapaik.decorators import registered_api_login_required
from ajapaik.ajapaik.forms import (
    AlbumSelectionForm,
    AreaSelectionForm,
    ConfirmGeotagForm,
    GameAlbumSelectionForm,
    GamePhotoSelectionForm,
    SubmitGeotagForm,
)
from ajapaik.ajapaik.models import (
    Album,
    AlbumPhoto,
    Area,
    DifficultyFeedback,
    GeoTag,
    Photo,
    Skip,
    _calc_trustworthiness,
)
from ajapaik.ajapaik.serializers import PhotoMiniSerializer
from ajapaik.ajapaik.views import _get_album_choices
from ajapaik.ajapaik_geotags.services import add_geotag, confirm_geotag


@registered_api_login_required
def geotag_add(request):
    submit_geotag_form = SubmitGeotagForm(request.POST)
    profile = request.get_user().profile
    context = {}
    was_flip_successful = None
    flip_response = ""
    if submit_geotag_form.is_valid():
        result = add_geotag(profile, submit_geotag_form.save(commit=False))
        was_flip_successful = result.was_flip_successful
        flip_response = result.flip_response
        context["estimated_location"] = [result.estimated_lat, result.estimated_lon]
        if result.estimated_azimuth:
            context["azimuth"] = result.estimated_azimuth
        context["current_score"] = result.points
        context["new_geotag_count"] = result.geotagger_count
        context["heatmap_points"] = result.heatmap_points
        context["feedback_message"] = result.feedback_message
    else:
        if (
            "lat" not in submit_geotag_form.cleaned_data
            and "lon" not in submit_geotag_form.cleaned_data
            and "photo_id" in submit_geotag_form.data
        ):
            Skip(user=profile, photo_id=submit_geotag_form.data["photo_id"]).save()
            if "user_skip_array" not in request.session:
                request.session["user_skip_array"] = []
            request.session["user_skip_array"].append(
                submit_geotag_form.data["photo_id"]
            )
            request.session.modified = True

    context["was_flip_successful"] = was_flip_successful
    context["flip_response"] = flip_response

    return HttpResponse(json.dumps(context), content_type="application/json")


@registered_api_login_required
def geotag_confirm(request):
    form = ConfirmGeotagForm(request.POST)
    profile = request.get_user().profile
    context = {"message": "OK"}
    if form.is_valid():
        result = confirm_geotag(profile, form.cleaned_data["photo"])
        context["new_geotag_count"] = result.geotagger_count

    return HttpResponse(json.dumps(context), content_type="application/json")


@registered_api_login_required
def difficulty_feedback(request):
    user_profile = request.get_user().profile
    # FIXME: Form, better error handling
    if not user_profile:
        return HttpResponse("Error", status=500)
    user_trustworthiness = _calc_trustworthiness(user_profile.pk)
    user_last_geotag = (
        GeoTag.objects.filter(user=user_profile).order_by("-created").first()
    )
    level = request.POST.get("level") or None
    photo_id = request.POST.get("photo_id") or None
    # FIXME: Why so many lines?
    if user_profile and level and photo_id and user_last_geotag:
        feedback_object = DifficultyFeedback()
        feedback_object.user_profile = user_profile
        feedback_object.level = level
        feedback_object.photo_id = photo_id
        feedback_object.trustworthiness = user_trustworthiness
        feedback_object.geotag = user_last_geotag
        feedback_object.save()
        photo = Photo.objects.get(id=photo_id)
        # FIXME: Shouldn't use costly set_calculated_fields here, maybe send extra var to lighten it
        photo.set_calculated_fields()
        photo.save()

    return HttpResponse("OK")


def geotaggers_modal(request, photo_id):
    limit = request.GET.get("limit")
    geotags = (
        GeoTag.objects.filter(photo_id=photo_id)
        .order_by("user", "-created")
        .distinct("user")
        .prefetch_related("user")
    )

    if limit is not None and limit.isdigit():
        geotags = geotags[: int(limit, 10)]

    geotags = sorted(geotags, key=operator.attrgetter("created"), reverse=True)
    geotaggers = []
    if len(geotags) < 1:
        return HttpResponse("No geotags found for image", status=404)
    for geotag in geotags:
        if geotag.user is None:
            if geotag.origin == GeoTag.REPHOTO or geotag.photo.source is None:
                geotaggers.append(
                    {
                        "name": _(dict(geotag.ORIGIN_CHOICES)[geotag.origin]),
                        "created": geotag.created,
                    }
                )
            else:
                geotaggers.append(
                    {"name": geotag.photo.source.name, "created": geotag.created}
                )
        else:
            geotaggers.append(
                {
                    "name": geotag.user.get_display_name,
                    "geotagger_id": geotag.user_id,
                    "created": geotag.created,
                }
            )
    context = {"geotaggers": geotaggers}
    return render(request, "geotaggers/_geotaggers_modal_content.html", context)


@ensure_csrf_cookie
def game(request):
    profile = request.get_user().profile
    user_has_likes = profile.likes.exists()
    user_has_rephotos = profile.photos.filter(rephoto_of__isnull=False).exists()
    area_selection_form = AreaSelectionForm(request.GET)
    album_selection_form = AlbumSelectionForm(
        request.GET,
        initial={
            "album": Album.objects.filter(is_public=True).order_by("-created").first()
        },
    )
    game_album_selection_form = GameAlbumSelectionForm(request.GET)
    game_photo_selection_form = GamePhotoSelectionForm(request.GET)
    album = None
    area = None
    context = {
        "albums": _get_album_choices(
            None, 0, 1
        )  # Where this is used? Ie. is albums variable used at all
    }

    if game_photo_selection_form.is_valid():
        photo = game_photo_selection_form.cleaned_data["photo"]
        context["photo"] = PhotoMiniSerializer(
            game_photo_selection_form.cleaned_data["photo"]
        ).data
        album_ids = (
            AlbumPhoto.objects.filter(photo_id=photo.id)
            .distinct("album_id")
            .values_list("album_id", flat=True)
        )
        album = (
            Album.objects.filter(id__in=album_ids, atype=Album.CURATED)
            .order_by("-created")
            .first()
        )
    elif game_album_selection_form.is_valid():
        album = game_album_selection_form.cleaned_data["album"]
    else:
        if area_selection_form.is_valid():
            area = area_selection_form.cleaned_data["area"]
        else:
            old_city_id = request.GET.get("city__pk") or None
            if old_city_id is not None:
                area = Area.objects.get(pk=old_city_id)
        context["area"] = area

    if album:
        context["album"] = album
        qs = album.photos.filter(rephoto_of__isnull=True)
        for sa in album.subalbums.exclude(atype=Album.AUTO):
            qs = qs | sa.photos.filter(rephoto_of__isnull=True)
        context["album_photo_count"] = qs.distinct("id").count()

    context["hostname"] = request.build_absolute_uri("/")
    if album:
        context["title"] = album.name
    elif area:
        context["title"] = area.name
    else:
        context["title"] = _("Geotagging game")
    context["is_game"] = True
    context["area_selection_form"] = area_selection_form
    context["album_selection_form"] = album_selection_form
    context["last_geotagged_photo_id"] = (
        Photo.objects.order_by(F("latest_geotag").desc(nulls_last=True)).first().id
    )
    context["ajapaik_facebook_link"] = settings.AJAPAIK_FACEBOOK_LINK
    context["user_has_likes"] = user_has_likes
    context["user_has_rephotos"] = user_has_rephotos

    return render(request, "common/game.html", context)
