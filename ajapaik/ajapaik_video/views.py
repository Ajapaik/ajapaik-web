import json

from django.http import HttpResponse
from django.shortcuts import get_object_or_404, render

from ajapaik.ajapaik.decorators import registered_api_login_required
from ajapaik.ajapaik.forms import VideoStillCaptureForm
from ajapaik.ajapaik.models import Video
from ajapaik.ajapaik.utils import is_ajax
from ajapaik.ajapaik_video.services import VideoFrameUnreadable, get_or_create_video_still


def video_slug(request, video_id, pseudo_slug=None):
    video = get_object_or_404(Video, pk=video_id)
    if is_ajax(request):
        template = "video/_video_modal.html"
    else:
        template = "video/video_view.html"

    return render(
        request,
        template,
        {
            "video": video,
        },
    )


@registered_api_login_required
def generate_still_from_video(request):
    profile = request.get_user().profile
    form = VideoStillCaptureForm(request.POST)
    context = {}
    if form.is_valid():
        try:
            still = get_or_create_video_still(
                profile,
                form.cleaned_data["video"],
                form.cleaned_data["album"],
                form.cleaned_data["timestamp"],
                request.build_absolute_uri,
            )
        except VideoFrameUnreadable:
            return HttpResponse(json.dumps(context), content_type="application/json", status=400)
        context["stillId"] = still.photo.id

    return HttpResponse(json.dumps(context), content_type="application/json")
