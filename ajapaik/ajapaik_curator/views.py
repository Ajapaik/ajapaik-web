import json

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.csrf import ensure_csrf_cookie
from rest_framework.renderers import JSONRenderer

from ajapaik.ajapaik.decorators import registered_api_login_required
from ajapaik.ajapaik.forms import (
    CuratorAlbumEditForm,
    CuratorWholeSetAlbumsSelectionForm,
)
from ajapaik.ajapaik.models import (
    Album,
    AlbumPhoto,
    Photo,
)
from ajapaik.ajapaik.serializers import (
    CuratorAlbumInfoSerializer,
    CuratorAlbumSelectionAlbumSerializer,
)
from ajapaik.ajapaik_curator.curator_drivers.common import CuratorSearchForm
from ajapaik.ajapaik_curator.services import (
    AlbumNotFound,
    CuratorAlbumChanges,
    CuratorSearchParams,
    InvalidParentAlbum,
    get_my_albums,
    get_my_imports,
    get_selectable_albums,
    run_curator_search,
    update_curator_album,
)
from ajapaik.ajapaik_curator.uploads import upload_curator_selection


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
        response = run_curator_search(CuratorSearchParams.from_form_data(form.cleaned_data))

    return HttpResponse(response, content_type="application/json")


def curator_my_album_list(request):
    user_profile = request.get_user().profile
    albums = get_my_albums(user_profile)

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
    albums = get_my_imports(user_profile)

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
        get_selectable_albums(user_profile), many=True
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

    cleaned = album_edit_form.cleaned_data
    try:
        result = update_curator_album(
            user_profile,
            album_id,
            CuratorAlbumChanges(
                name=cleaned["name"],
                description=cleaned["description"],
                open=cleaned["open"],
                is_public=cleaned["is_public"],
                parent_album_id=cleaned["parent_album_id"],
                area_lat=cleaned["areaLat"],
                area_lng=cleaned["areaLng"],
            ),
        )
    except AlbumNotFound:
        return HttpResponse("Album does not exist", status=404)
    except InvalidParentAlbum:
        return HttpResponse("Invalid parent album", status=500)

    album = result.album
    return JsonResponse(
        {
            "status": "OK",
            "id": album.id,
            "name": album.name,
            "photo_count": album.photo_count_with_subalbums,
            "parent_changed": result.parent_changed,
        }
    )


@registered_api_login_required
def curator_photo_upload_handler(request):
    profile = request.get_user().profile
    curator_album_selection_form = CuratorWholeSetAlbumsSelectionForm(request.POST)
    selection_json = request.POST.get("selection")

    if selection_json:
        selection = json.loads(selection_json)
    else:
        selection = None

    if not selection or not profile or not curator_album_selection_form.is_valid():
        if not selection:
            error = _("Please add pictures to your album")
        else:
            error = _("Not enough data submitted")
        context = {"error": error}
        return HttpResponse(json.dumps(context), content_type="application/json")

    context = upload_curator_selection(
        profile,
        selection,
        request.POST.getlist("albums"),
        request.POST.get("autoAlbumId"),
        request.POST.get("eteraToken"),
        request.build_absolute_uri(reverse("game")),
    )
    return HttpResponse(json.dumps(context), content_type="application/json")
