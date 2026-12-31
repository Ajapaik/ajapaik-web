from django.db import transaction
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.photos.serializers import PhotoDetailSerializer
from ajapaik.ajapaik.api_v2.videos.serializers import NewVideoStillSerializer, VideoSerializer
from ajapaik.ajapaik.models import Video
from ajapaik.ajapaik.photo_service import get_photo_detail
from ajapaik.ajapaik_video.services import VideoFrameUnreadable, get_or_create_video_still


def _get_video(video_id: int) -> Video:
    video = Video.objects.select_related("source").filter(pk=video_id).first()
    if video is None:
        raise NotFound
    return video


class VideoDetailView(V2APIMixin, APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=VideoSerializer)
    def get(self, request: Request, video_id: int) -> Response:
        return Response(VideoSerializer(_get_video(video_id)).data)


class VideoStillView(V2APIMixin, APIView):
    """Make a photo of a video frame. A still at the same time is made only once; it is returned with 200."""

    @extend_schema(request=NewVideoStillSerializer, responses={200: PhotoDetailSerializer, 201: PhotoDetailSerializer})
    def post(self, request: Request, video_id: int) -> Response:
        video = _get_video(video_id)
        profile = request.user.profile
        serializer = NewVideoStillSerializer(data=request.data, context={"profile": profile})
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                still = get_or_create_video_still(
                    profile,
                    video,
                    serializer.validated_data["album_id"],
                    serializer.validated_data["timestamp_ms"],
                    request.build_absolute_uri,
                )
        except VideoFrameUnreadable as exc:
            raise ValidationError({"timestamp_ms": [_("The video has no frame at this time.")]}) from exc
        detail = get_photo_detail(still.photo.id, profile)
        return Response(
            PhotoDetailSerializer(detail).data, status=status.HTTP_201_CREATED if still.created else status.HTTP_200_OK
        )
