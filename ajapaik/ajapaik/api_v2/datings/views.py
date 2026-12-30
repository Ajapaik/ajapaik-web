from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.datings.serializers import NewDatingSerializer, PhotoDatingSerializer
from ajapaik.ajapaik.api_v2.exceptions import Conflict
from ajapaik.ajapaik.api_v2.permissions import IsRegisteredUserOrReadOnly
from ajapaik.ajapaik.models import Dating, Photo, Profile
from ajapaik.ajapaik_datings.services import (
    DatingAlreadyConfirmed,
    DatingAlreadyExists,
    OwnDatingConfirmation,
    add_dating,
    confirm_dating,
    get_photo_datings,
)


def _current_profile(request: Request) -> Profile | None:
    return request.user.profile if request.user.is_authenticated else None


def _dating_response(dating: Dating, profile: Profile | None, status_code: int) -> Response:
    dating = get_photo_datings(dating.photo, profile).get(pk=dating.pk)
    return Response(PhotoDatingSerializer(dating).data, status=status_code)


class PhotoDatingListView(V2APIMixin, APIView):
    """Datings of a photo, oldest first. Anyone may read; registered users may add a dating."""

    permission_classes = [IsRegisteredUserOrReadOnly]

    @staticmethod
    def _get_photo(photo_id: int) -> Photo:
        photo = Photo.objects.filter(pk=photo_id).first()
        if photo is None:
            raise NotFound
        return photo

    @extend_schema(responses=PhotoDatingSerializer(many=True))
    def get(self, request: Request, photo_id: int) -> Response:
        datings = get_photo_datings(self._get_photo(photo_id), _current_profile(request))
        return Response(PhotoDatingSerializer(datings, many=True).data)

    @extend_schema(request=NewDatingSerializer, responses={201: PhotoDatingSerializer})
    def post(self, request: Request, photo_id: int) -> Response:
        photo = self._get_photo(photo_id)
        serializer = NewDatingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = request.user.profile
        try:
            dating = add_dating(profile, photo, serializer.validated_data)
        except DatingAlreadyExists as exc:
            raise Conflict(_("You have already added this dating.")) from exc
        return _dating_response(dating, profile, status.HTTP_201_CREATED)


class DatingConfirmationView(V2APIMixin, APIView):
    """Confirm another user's dating."""

    @extend_schema(request=None, responses={201: PhotoDatingSerializer})
    def post(self, request: Request, dating_id: int) -> Response:
        dating = Dating.objects.select_related("photo").filter(pk=dating_id).first()
        if dating is None:
            raise NotFound
        profile = request.user.profile
        try:
            confirm_dating(profile, dating)
        except OwnDatingConfirmation as exc:
            raise PermissionDenied(_("You cannot confirm your own dating.")) from exc
        except DatingAlreadyConfirmed as exc:
            raise Conflict(_("You have already confirmed this dating.")) from exc
        return _dating_response(dating, profile, status.HTTP_201_CREATED)
