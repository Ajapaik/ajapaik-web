from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework.generics import ListAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.photo_selection.serializers import (
    PhotoSelectionChangesSerializer,
    PhotoSelectionSerializer,
)
from ajapaik.ajapaik.api_v2.photos.serializers import GalleryPhotoSerializer
from ajapaik.ajapaik.gallery_service import get_liked_photo_ids
from ajapaik.ajapaik.models import Photo
from ajapaik.ajapaik.photo_selection_service import (
    change_photo_selection,
    get_photo_selection,
    get_selected_photo_ids,
    save_selected_photo_ids,
)


class PhotoSelectionView(V2APIMixin, APIView):
    """The current user's photo selection, kept in the session and shared with the legacy selection."""

    @extend_schema(responses=PhotoSelectionSerializer)
    def get(self, request: Request) -> Response:
        return Response(PhotoSelectionSerializer(get_photo_selection(request.session)).data)

    @extend_schema(request=PhotoSelectionChangesSerializer, responses=PhotoSelectionSerializer)
    def patch(self, request: Request) -> Response:
        serializer = PhotoSelectionChangesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        selection = change_photo_selection(request.session, **serializer.validated_data)
        return Response(PhotoSelectionSerializer(selection).data)

    @extend_schema(request=None, responses=PhotoSelectionSerializer)
    def delete(self, request: Request) -> Response:
        """Clear the selection."""
        save_selected_photo_ids(request.session, [])
        return Response(PhotoSelectionSerializer(get_photo_selection(request.session)).data)


class PhotoSelectionPhotoListView(V2APIMixin, ListAPIView):
    """The selected photos as gallery cards, by ascending id; deleted photos are left out."""

    serializer_class = GalleryPhotoSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> QuerySet[Photo]:
        return Photo.objects.filter(pk__in=get_selected_photo_ids(self.request.session)).order_by("id")

    def list(self, request: Request, *args: object, **kwargs: object) -> Response:
        photos = list(self.paginate_queryset(self.get_queryset()))
        context = {
            "liked_photo_ids": get_liked_photo_ids(request.user.profile, photos),
            "selected_photo_ids": {photo.id for photo in photos},
        }
        return self.get_paginated_response(GalleryPhotoSerializer(photos, many=True, context=context).data)
