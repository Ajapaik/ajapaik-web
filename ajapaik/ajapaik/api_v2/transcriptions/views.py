from django.db.models import QuerySet
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.exceptions import Conflict
from ajapaik.ajapaik.api_v2.permissions import IsRegisteredUserOrReadOnly
from ajapaik.ajapaik.api_v2.transcriptions.serializers import (
    NewTranscriptionSerializer,
    TranscriptionSerializer,
    TranscriptionSubmissionSerializer,
)
from ajapaik.ajapaik.decorators import _is_registered_user
from ajapaik.ajapaik.models import Photo, Profile, Transcription
from ajapaik.ajapaik.transcription_service import (
    TranscriptionAlreadyConfirmed,
    TranscriptionSubmissionStatus,
    confirm_transcription,
    get_photo_transcriptions,
    submit_transcription,
)


def _viewer(request: Request) -> Profile | None:
    return request.user.profile if _is_registered_user(request.user) else None


def _get_photo(photo_id: int) -> Photo:
    photo = Photo.objects.filter(pk=photo_id).first()
    if photo is None:
        raise NotFound
    return photo


def _annotated(transcription: Transcription, profile: Profile) -> Transcription:
    return get_photo_transcriptions(transcription.photo, profile).get(pk=transcription.pk)


class PhotoTranscriptionListView(V2APIMixin, ListAPIView):
    """Transcriptions of a photo's text, most confirmed first. Anyone may read; registered users may submit."""

    permission_classes = [IsRegisteredUserOrReadOnly]
    serializer_class = TranscriptionSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> QuerySet[Transcription]:
        return get_photo_transcriptions(_get_photo(self.kwargs["photo_id"]), _viewer(self.request))

    def get_serializer_context(self) -> dict[str, object]:
        return {**super().get_serializer_context(), "profile": _viewer(self.request)}

    @extend_schema(
        request=NewTranscriptionSerializer,
        responses={200: TranscriptionSubmissionSerializer, 201: TranscriptionSubmissionSerializer},
    )
    def post(self, request: Request, photo_id: int) -> Response:
        """Submit the user's transcription; each user has one per photo, so a second submit updates it.

        201 when added; 200 when the user's transcription was updated, or when another user had already
        submitted the same text and it was confirmed instead.
        """
        photo = _get_photo(photo_id)
        serializer = NewTranscriptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = request.user.profile
        submission = submit_transcription(profile, photo, serializer.validated_data["text"])
        data = TranscriptionSubmissionSerializer(
            {"status": submission.status, "transcription": _annotated(submission.transcription, profile)},
            context={"profile": profile},
        ).data
        added = submission.status == TranscriptionSubmissionStatus.ADDED
        return Response(data, status=status.HTTP_201_CREATED if added else status.HTTP_200_OK)


class TranscriptionConfirmationView(V2APIMixin, APIView):
    """Confirm a transcription as correct."""

    @extend_schema(request=None, responses={201: TranscriptionSerializer})
    def post(self, request: Request, transcription_id: int) -> Response:
        transcription = Transcription.objects.select_related("photo").filter(pk=transcription_id).first()
        if transcription is None:
            raise NotFound
        profile = request.user.profile
        try:
            confirm_transcription(profile, transcription)
        except TranscriptionAlreadyConfirmed as exc:
            raise Conflict(_("You have already confirmed this transcription.")) from exc
        data = TranscriptionSerializer(_annotated(transcription, profile), context={"profile": profile}).data
        return Response(data, status=status.HTTP_201_CREATED)
