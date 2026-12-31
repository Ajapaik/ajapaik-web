from dataclasses import replace

from django.db import transaction
from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotAuthenticated, NotFound
from rest_framework.generics import ListAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.permissions import IsRegisteredUserOrReadOnly
from ajapaik.ajapaik.api_v2.photos.serializers import (
    LIKE_LEVELS,
    GalleryPageSerializer,
    GalleryQuerySerializer,
    NewPhotoSerializer,
    NewRephotoSerializer,
    PhotoDetailSerializer,
    PhotoLikeRequestSerializer,
    PhotoLikeSerializer,
    RephotoSerializer,
)
from ajapaik.ajapaik.decorators import _is_registered_user
from ajapaik.ajapaik.gallery_service import get_gallery_page
from ajapaik.ajapaik.models import Photo
from ajapaik.ajapaik.photo_selection_service import get_selected_photo_ids
from ajapaik.ajapaik.photo_service import get_photo_detail, get_photo_rephotos, set_photo_like
from ajapaik.ajapaik_upload.services import add_user_photo
from ajapaik.ajapaik_upload.rephoto.services import (
    add_rephoto,
    client_upload_lock,
    complete_rephoto_upload,
    find_recent_duplicate,
    remember_client_upload,
)


class GalleryView(V2APIMixin, APIView):
    """The gallery: original photos, filtered and sorted with named query parameters.

    Registered users may upload a historic photo.
    """

    permission_classes = [IsRegisteredUserOrReadOnly]
    parser_classes = [MultiPartParser]

    @extend_schema(
        operation_id="photos_list",
        parameters=[GalleryQuerySerializer],
        responses=GalleryPageSerializer,
    )
    def get(self, request: Request) -> Response:
        profile = request.user.profile if _is_registered_user(request.user) else None
        serializer = GalleryQuerySerializer(data=request.query_params, context={"profile": profile})
        serializer.is_valid(raise_exception=True)
        query = serializer.to_query()
        if query.liked_only and profile is None:
            raise NotAuthenticated
        context = {"selected_photo_ids": get_selected_photo_ids(request.session) if profile else set()}
        return Response(GalleryPageSerializer(get_gallery_page(profile, query), context=context).data)

    @extend_schema(request={"multipart/form-data": NewPhotoSerializer}, responses={201: PhotoDetailSerializer})
    def post(self, request: Request) -> Response:
        """Upload a historic photo into one or more albums."""
        profile = request.user.profile
        serializer = NewPhotoSerializer(data=request.data, context={"profile": profile})
        serializer.is_valid(raise_exception=True)
        with transaction.atomic():
            photo = add_user_photo(profile, serializer.to_photo(), serializer.validated_data["album_ids"])
        return Response(PhotoDetailSerializer(get_photo_detail(photo.id, profile)).data, status=status.HTTP_201_CREATED)


class PhotoDetailView(V2APIMixin, APIView):
    """An original photo. Rephotos are listed separately under ``rephotos/``."""

    permission_classes = [AllowAny]

    @extend_schema(responses=PhotoDetailSerializer)
    def get(self, request: Request, photo_id: int) -> Response:
        profile = request.user.profile if _is_registered_user(request.user) else None
        detail = get_photo_detail(photo_id, profile)
        if detail is None:
            raise NotFound
        if detail.viewer is not None:
            selected = photo_id in get_selected_photo_ids(request.session)
            detail = replace(detail, viewer=replace(detail.viewer, selected=selected))
        return Response(PhotoDetailSerializer(detail).data)


class PhotoRephotoListView(V2APIMixin, ListAPIView):
    """Rephotos of an original photo, oldest first. Anyone may read; registered users may upload a rephoto."""

    permission_classes = [IsRegisteredUserOrReadOnly]
    parser_classes = [MultiPartParser]
    serializer_class = RephotoSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> QuerySet[Photo]:
        rephotos = get_photo_rephotos(self.kwargs["photo_id"])
        if rephotos is None:
            raise NotFound
        return rephotos

    @extend_schema(request=NewRephotoSerializer, responses={200: RephotoSerializer, 201: RephotoSerializer})
    def post(self, request: Request, photo_id: int) -> Response:
        """Upload a rephoto. A retry or a repeated upload within 90 seconds returns the existing rephoto with 200."""
        photo = Photo.objects.filter(pk=photo_id, rephoto_of__isnull=True).first()
        if photo is None:
            raise NotFound
        serializer = NewRephotoSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = request.user.profile
        client_upload_id = serializer.validated_data["client_upload_id"]
        overlay_flipped = serializer.validated_data["overlay_flipped"]
        with client_upload_lock(client_upload_id) as uploaded_id:
            existing = Photo.objects.filter(pk=uploaded_id).first() if uploaded_id else None
            existing = existing or find_recent_duplicate(profile, photo)
            if existing is not None:
                remember_client_upload(client_upload_id, existing.pk)
                return Response(RephotoSerializer(existing).data)
            with transaction.atomic():
                rephoto = add_rephoto(profile, photo, serializer.to_upload(), overlay_flipped=overlay_flipped)
                complete_rephoto_upload(profile, photo, overlay_flipped)
            remember_client_upload(client_upload_id, rephoto.pk)
        rephoto.refresh_from_db()
        return Response(RephotoSerializer(rephoto).data, status=status.HTTP_201_CREATED)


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
