import json

from django.http import HttpResponse

from ajapaik.ajapaik.decorators import registered_api_login_required
from ajapaik.ajapaik.forms import DatingConfirmForm, DatingSubmitForm
from ajapaik.ajapaik.models import Photo
from ajapaik.ajapaik.serializers import DatingSerializer
from ajapaik.ajapaik_datings.services import (
    DatingAlreadyConfirmed,
    DatingAlreadyExists,
    NewDating,
    OwnDatingConfirmation,
    add_dating,
    confirm_dating,
    get_photo_datings,
)


@registered_api_login_required
def submit_dating(request):
    profile = request.get_user().profile
    form = DatingSubmitForm(request.POST.copy())
    confirm_form = DatingConfirmForm(request.POST)
    form.data["profile"] = profile.id
    if form.is_valid():
        cleaned = form.cleaned_data
        try:
            add_dating(
                profile,
                cleaned["photo"],
                NewDating(
                    raw=cleaned["raw"],
                    comment=cleaned["comment"],
                    start=cleaned["start"],
                    start_approximate=cleaned["start_approximate"],
                    start_accuracy=cleaned["start_accuracy"],
                    end=cleaned["end"],
                    end_approximate=cleaned["end_approximate"],
                    end_accuracy=cleaned["end_accuracy"],
                ),
            )
        except DatingAlreadyExists:
            return HttpResponse("Dating exists", status=400)
        return HttpResponse("OK")
    elif confirm_form.is_valid():
        try:
            confirm_dating(profile, confirm_form.cleaned_data["id"])
        except (DatingAlreadyConfirmed, OwnDatingConfirmation):
            return HttpResponse(
                "Already confirmed or confirming your own dating", status=400
            )
        return HttpResponse("OK")
    else:
        return HttpResponse("Invalid data", status=400)


def get_datings(request, photo_id):
    photo = Photo.objects.filter(pk=photo_id).first()
    profile = request.get_user().profile
    context = {}
    if photo:
        datings = get_photo_datings(photo, profile)
        datings_serialized = DatingSerializer(datings, many=True).data
        context["datings"] = datings_serialized

    return HttpResponse(json.dumps(context), content_type="application/json")
