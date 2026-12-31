from django.db.models import QuerySet
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListCreateAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.exceptions import Conflict
from ajapaik.ajapaik.api_v2.geotags.serializers import (
    GeotagConfirmationSerializer,
    GeotagResultSerializer,
    GeotagSerializer,
    NewGeotagSerializer,
)
from ajapaik.ajapaik.api_v2.permissions import IsRegisteredUserOrReadOnly
from ajapaik.ajapaik.models import GeoTag, Photo
from ajapaik.ajapaik_geotags.services import add_geotag, confirm_geotag, get_photo_geotags


def _get_original_photo(photo_id: int) -> Photo:
    photo = Photo.objects.filter(pk=photo_id, rephoto_of__isnull=True).first()
    if photo is None:
        raise NotFound
    return photo


class PhotoGeotagListView(V2APIMixin, ListCreateAPIView):
    """Geotags of an original photo, newest first. Anyone may read; registered users may add a geotag."""

    permission_classes = [IsRegisteredUserOrReadOnly]
    serializer_class = GeotagSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> QuerySet[GeoTag]:
        return get_photo_geotags(_get_original_photo(self.kwargs["photo_id"]))

    @extend_schema(request=NewGeotagSerializer, responses={201: GeotagResultSerializer})
    def post(self, request: Request, photo_id: int) -> Response:
        photo = _get_original_photo(photo_id)
        serializer = NewGeotagSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = add_geotag(request.user.profile, serializer.to_geotag(photo))
        return Response(GeotagResultSerializer(result).data, status=status.HTTP_201_CREATED)


class PhotoGeotagConfirmationView(V2APIMixin, APIView):
    """Confirm the estimated location of an original photo.

    A user can confirm again only after the estimated location has changed.
    """

    @extend_schema(request=None, responses={201: GeotagConfirmationSerializer})
    def post(self, request: Request, photo_id: int) -> Response:
        photo = _get_original_photo(photo_id)
        if photo.lat is None or photo.lon is None:
            raise Conflict(_("This photo has no location to confirm."))
        result = confirm_geotag(request.user.profile, photo)
        if not result.confirmed:
            raise Conflict(_("You have already confirmed this location."))
        return Response(GeotagConfirmationSerializer(result).data, status=status.HTTP_201_CREATED)
