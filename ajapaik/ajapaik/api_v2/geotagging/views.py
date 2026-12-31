from dataclasses import dataclass, replace

from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.exceptions import Conflict
from ajapaik.ajapaik.api_v2.geotagging.serializers import (
    DifficultyFeedbackRequestSerializer,
    DifficultyFeedbackSerializer,
    GeotaggingStateSerializer,
    NextPhotoQuerySerializer,
    NextPhotoToGeotagSerializer,
)
from ajapaik.ajapaik.models import GeoTag, Photo
from ajapaik.ajapaik.photo_selection_service import get_selected_photo_ids
from ajapaik.ajapaik.photo_service import PhotoDetail, get_photo_detail
from ajapaik.ajapaik_geotags.services import (
    GeotaggingState,
    NextPhotoToGeotag,
    add_difficulty_feedback,
    choose_next_photo_to_geotag,
    get_geotagging_state,
    get_photos_to_geotag,
    get_session_skipped_photo_ids,
    skip_photo_to_geotag,
)


@dataclass(frozen=True)
class _NextPhoto:
    photo: PhotoDetail | None
    geotagging: GeotaggingState | None
    progress: NextPhotoToGeotag


def _get_original_photo(photo_id: int) -> Photo:
    photo = Photo.objects.filter(pk=photo_id, rephoto_of__isnull=True).first()
    if photo is None:
        raise NotFound
    return photo


class NextPhotoToGeotagView(V2APIMixin, APIView):
    """The next photo of the geotagging game, counted as viewed.

    New users get the easiest photos first. Photos skipped in this session come back only in later sessions.
    """

    @extend_schema(parameters=[NextPhotoQuerySerializer], responses=NextPhotoToGeotagSerializer)
    def get(self, request: Request) -> Response:
        profile = request.user.profile
        query = NextPhotoQuerySerializer(data=request.query_params, context={"profile": profile})
        query.is_valid(raise_exception=True)
        next_photo = choose_next_photo_to_geotag(
            profile,
            get_photos_to_geotag(query.validated_data["album"], query.validated_data["area"]),
            get_session_skipped_photo_ids(request.session),
        )
        detail = geotagging = None
        if next_photo.photo is not None:
            detail = get_photo_detail(next_photo.photo.id, profile)
            selected = next_photo.photo.id in get_selected_photo_ids(request.session)
            detail = replace(detail, viewer=replace(detail.viewer, selected=selected))
            geotagging = get_geotagging_state(profile, next_photo.photo)
        return Response(NextPhotoToGeotagSerializer(_NextPhoto(detail, geotagging, next_photo)).data)


class PhotoGeotaggingStateView(V2APIMixin, APIView):
    """What the geotagging game shows about an original photo besides its details."""

    @extend_schema(responses=GeotaggingStateSerializer)
    def get(self, request: Request, photo_id: int) -> Response:
        state = get_geotagging_state(request.user.profile, _get_original_photo(photo_id))
        return Response(GeotaggingStateSerializer(state).data)


class PhotoGeotaggingSkipView(V2APIMixin, APIView):
    """Skip an original photo in the geotagging game; it comes back only in later sessions."""

    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request, photo_id: int) -> Response:
        skip_photo_to_geotag(request.user.profile, _get_original_photo(photo_id), request.session)
        return Response(status=status.HTTP_204_NO_CONTENT)


class PhotoDifficultyFeedbackView(V2APIMixin, APIView):
    """Rate how much the location depicted on an original photo has changed, after geotagging it.

    The rating is linked to the user's latest geotag of the photo and sets which photos new users get first.
    """

    @extend_schema(request=DifficultyFeedbackRequestSerializer, responses={201: DifficultyFeedbackSerializer})
    def post(self, request: Request, photo_id: int) -> Response:
        photo = _get_original_photo(photo_id)
        serializer = DifficultyFeedbackRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = request.user.profile
        geotag = GeoTag.objects.filter(user=profile, photo=photo).order_by("-created").first()
        if geotag is None:
            raise Conflict(_("Geotag the photo before rating how much its location has changed."))
        feedback = add_difficulty_feedback(profile, photo, geotag, serializer.validated_data["level"])
        return Response(DifficultyFeedbackSerializer(feedback).data, status=status.HTTP_201_CREATED)
