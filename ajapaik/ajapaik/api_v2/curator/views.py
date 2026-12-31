import json

from django.db.models import QuerySet
from django.urls import reverse
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.curator.serializers import (
    AlbumChoiceSerializer,
    CuratorAlbumCreateSerializer,
    CuratorAlbumDetailSerializer,
    CuratorAlbumUpdateResultSerializer,
    CuratorAlbumUpdateSerializer,
    CuratorSearchParamsSerializer,
    CuratorUploadRequestSerializer,
    CuratorUploadResultSerializer,
    MyAlbumListItemSerializer,
    MyImportSerializer,
    ParentAlbumCandidateQuerySerializer,
)
from ajapaik.ajapaik.models import Album
from ajapaik.ajapaik_curator.services import (
    AlbumNotFound,
    CuratorAlbumChanges,
    InvalidParentAlbum,
    create_curator_album,
    get_my_album,
    get_my_albums,
    get_my_imports,
    get_parent_album_candidates,
    get_selectable_albums,
    run_curator_search,
    update_curator_album,
)
from ajapaik.ajapaik_curator.uploads import upload_curator_photos


class MyAlbumListView(V2APIMixin, ListAPIView):
    """Curated and person albums owned by the current user, newest first. Any registered user may create one."""

    serializer_class = MyAlbumListItemSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> QuerySet[Album]:
        if getattr(self, "swagger_fake_view", False):
            return Album.objects.none()
        return get_my_albums(self.request.user.profile)

    @extend_schema(request=CuratorAlbumCreateSerializer, responses={201: CuratorAlbumDetailSerializer})
    def post(self, request: Request) -> Response:
        serializer = CuratorAlbumCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            album = create_curator_album(request.user.profile, serializer.to_album_type(), serializer.to_changes())
        except InvalidParentAlbum as exc:
            raise ValidationError({"parent_album_id": [_("Invalid parent album.")]}) from exc
        return Response(CuratorAlbumDetailSerializer(album).data, status=status.HTTP_201_CREATED)


class MyAlbumDetailView(V2APIMixin, APIView):
    @extend_schema(responses=CuratorAlbumDetailSerializer)
    def get(self, request: Request, album_id: int) -> Response:
        try:
            album = get_my_album(request.user.profile, album_id)
        except AlbumNotFound as exc:
            raise NotFound from exc
        return Response(CuratorAlbumDetailSerializer(album).data)

    @extend_schema(
        request=CuratorAlbumUpdateSerializer,
        responses=CuratorAlbumUpdateResultSerializer,
    )
    def put(self, request: Request, album_id: int) -> Response:
        serializer = CuratorAlbumUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = update_curator_album(
                request.user.profile,
                album_id,
                CuratorAlbumChanges(**serializer.validated_data),
            )
        except AlbumNotFound as exc:
            raise NotFound from exc
        except InvalidParentAlbum as exc:
            raise ValidationError({"parent_album_id": [_("Invalid parent album.")]}) from exc

        return Response(CuratorAlbumUpdateResultSerializer(result).data)


class MyImportListView(V2APIMixin, ListAPIView):
    """Albums created automatically for the current user's curator imports, newest first."""

    serializer_class = MyImportSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> QuerySet[Album]:
        if getattr(self, "swagger_fake_view", False):
            return Album.objects.none()
        return get_my_imports(self.request.user.profile)


class SelectableAlbumListView(V2APIMixin, ListAPIView):
    """Albums the current user may add curated photos to, ordered by name."""

    serializer_class = AlbumChoiceSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> QuerySet[Album]:
        if getattr(self, "swagger_fake_view", False):
            return Album.objects.none()
        return get_selectable_albums(self.request.user.profile).only("id", "name", "open")


class ParentAlbumCandidateListView(V2APIMixin, APIView):
    """Top-level albums the current user may use as a parent album, newest first, at most 50."""

    @extend_schema(
        parameters=[ParentAlbumCandidateQuerySerializer],
        responses=AlbumChoiceSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        query = ParentAlbumCandidateQuerySerializer(
            data={"q": request.query_params.get("q", ""), "exclude": request.query_params.getlist("exclude")}
        )
        query.is_valid(raise_exception=True)
        albums = get_parent_album_candidates(
            request.user.profile, query.validated_data["q"], query.validated_data["exclude"]
        )
        return Response(AlbumChoiceSerializer(albums, many=True).data)


class CuratorSearchView(V2APIMixin, APIView):
    """Search external archives. The result format is defined by the archive drivers."""

    @extend_schema(request=CuratorSearchParamsSerializer, responses=OpenApiTypes.OBJECT)
    def post(self, request: Request) -> Response:
        serializer = CuratorSearchParamsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(json.loads(run_curator_search(serializer.validated_data)))


class CuratorUploadView(V2APIMixin, APIView):
    """Import a list of search results into the selected albums in one request."""

    @extend_schema(request=CuratorUploadRequestSerializer, responses=CuratorUploadResultSerializer)
    def post(self, request: Request) -> Response:
        serializer = CuratorUploadRequestSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        result = upload_curator_photos(
            request.user.profile,
            data["photos"],
            data["album_ids"],
            data["auto_album_id"],
            data["etera_token"],
            request.build_absolute_uri(reverse("game")),
        )
        return Response(CuratorUploadResultSerializer(result).data)
