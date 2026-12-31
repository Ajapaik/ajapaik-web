from datetime import datetime

from allauth.socialaccount.models import SocialAccount
from django.db.transaction import atomic
from django.http import HttpRequest, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt

from ajapaik.ajapaik.models import Photo
from ajapaik.ajapaik_upload.rephoto.services import (
    RephotoUpload,
    add_rephoto,
    client_upload_lock,
    complete_rephoto_upload,
    find_recent_duplicate,
    remember_client_upload,
)


def _parse_float(val) -> float | None:
    if val not in (None, "", "null", "undefined"):
        try:
            return float(val)
        except (ValueError, TypeError):
            return None
    return None


def _parse_date_taken(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return timezone.make_aware(datetime.strptime(value, "%d.%m.%Y %H:%M"))
    except ValueError:
        return None


@atomic
@csrf_exempt
def rephoto_upload(request: HttpRequest, photo_id: int) -> JsonResponse:
    if request.method != "POST":
        return JsonResponse({"message": "Unsupported HTTP Method"}, status=405)

    photo = get_object_or_404(Photo, pk=photo_id)
    profile = request.get_user().profile
    django_user = request.get_user()
    social_account = (
        SocialAccount.objects.filter(user=request.user).first()
        if request.user.is_authenticated
        else None
    )
    if (
        not social_account
        and not django_user.email
        and not (django_user.is_superuser or django_user.is_staff)
    ):
        return JsonResponse({"error": _("Non-authenticated user")})

    client_upload_id = request.POST.get("client_upload_id")
    with client_upload_lock(client_upload_id) as uploaded_id:
        if uploaded_id:
            return JsonResponse({"new_id": uploaded_id})

        data = request.POST
        is_flip = data.get("flip") in (True, "true", "True", "1", 1)

        recent_duplicate = find_recent_duplicate(profile, photo)
        if recent_duplicate:
            remember_client_upload(client_upload_id, recent_duplicate.pk)
            return JsonResponse({"new_id": recent_duplicate.pk})

        new_id = None
        for f in request.FILES.getlist("user_file[]"):
            upload = RephotoUpload(
                image=f,
                cropped_image=request.FILES.get("cropped_file"),
                lat=_parse_float(data.get("lat")),
                lon=_parse_float(data.get("lon")),
                yaw=_parse_float(data.get("yaw")),
                pitch=_parse_float(data.get("pitch")),
                roll=_parse_float(data.get("roll")),
                gps_accuracy=_parse_float(data.get("accuracy")),
                scale_factor=_parse_float(data.get("scale_factor")),
                description=data.get("description"),
                date_text=data.get("date_text"),
                date_taken=_parse_date_taken(data.get("dateTaken")),
            )
            new_id = add_rephoto(profile, photo, upload, overlay_flipped=is_flip).pk

        complete_rephoto_upload(profile, photo, is_flip)

        if new_id:
            remember_client_upload(client_upload_id, new_id)

        return JsonResponse({"new_id": new_id})


from django.contrib.auth.decorators import login_required


@login_required
def rephoto_capture(request, photo_id):
    from django.shortcuts import render

    photo = get_object_or_404(Photo, pk=photo_id)
    return render(request, "rephoto_upload/capture.html", {"photo": photo})
