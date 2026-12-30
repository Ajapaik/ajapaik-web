from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotAuthenticated, NotFound
from rest_framework.generics import ListAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.photos.serializers import (
    LIKE_LEVELS,
    GalleryPageSerializer,
    GalleryQuerySerializer,
    PhotoDetailSerializer,
    PhotoLikeRequestSerializer,
    PhotoLikeSerializer,
    RephotoSerializer,
)
from ajapaik.ajapaik.decorators import _is_registered_user
from ajapaik.ajapaik.gallery_service import get_gallery_page
from ajapaik.ajapaik.models import Photo
from ajapaik.ajapaik.photo_service import get_photo_detail, get_photo_rephotos, set_photo_like


class GalleryView(V2APIMixin, APIView):
    """The gallery: original photos, filtered and sorted with named query parameters."""

    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="photos_list",
        parameters=[GalleryQuerySerializer],
        responses=GalleryPageSerializer,
    )
    def get(self, request: Request) -> Response:
        serializer = GalleryQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        query = serializer.to_query()
        profile = request.user.profile if _is_registered_user(request.user) else None
        if query.liked_only and profile is None:
            raise NotAuthenticated
        return Response(GalleryPageSerializer(get_gallery_page(profile, query)).data)


class PhotoDetailView(V2APIMixin, APIView):
    """An original photo. Rephotos are listed separately under ``rephotos/``."""

    permission_classes = [AllowAny]

    @extend_schema(responses=PhotoDetailSerializer)
    def get(self, request: Request, photo_id: int) -> Response:
        profile = request.user.profile if _is_registered_user(request.user) else None
        detail = get_photo_detail(photo_id, profile)
        if detail is None:
            raise NotFound
        return Response(PhotoDetailSerializer(detail).data)


class PhotoRephotoListView(V2APIMixin, ListAPIView):
    """Rephotos of an original photo, oldest first."""

    permission_classes = [AllowAny]
    serializer_class = RephotoSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> QuerySet[Photo]:
        rephotos = get_photo_rephotos(self.kwargs["photo_id"])
        if rephotos is None:
            raise NotFound
        return rephotos


class PhotoLikeView(V2APIMixin, APIView):
    """The current user's like of a photo: PUT sets "like" or "love", DELETE removes it."""

    @staticmethod
    def _get_photo(photo_id: int) -> Photo:
        photo = Photo.objects.filter(pk=photo_id).first()
        if photo is None:
            raise NotFound
        return photo

    @extend_schema(request=PhotoLikeRequestSerializer, responses=PhotoLikeSerializer)
    def put(self, request: Request, photo_id: int) -> Response:
        photo = self._get_photo(photo_id)
        serializer = PhotoLikeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        level = LIKE_LEVELS[serializer.validated_data["level"]]
        return Response(PhotoLikeSerializer(set_photo_like(request.user.profile, photo, level)).data)

    @extend_schema(request=None, responses=PhotoLikeSerializer)
    def delete(self, request: Request, photo_id: int) -> Response:
        photo = self._get_photo(photo_id)
        return Response(PhotoLikeSerializer(set_photo_like(request.user.profile, photo, 0)).data)
