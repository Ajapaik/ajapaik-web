import json
from dataclasses import fields as dataclass_fields
from typing import Any

from django.db.models import QuerySet
from django.urls import reverse
from django.utils.translation import gettext as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_dataclasses.serializers import DataclassSerializer

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.forms import CuratorPhotoUploadForm
from ajapaik.ajapaik.models import Album
from ajapaik.ajapaik_curator.services import (
    AlbumNotFound,
    CuratorAlbumChanges,
    CuratorSearchParams,
    InvalidParentAlbum,
    get_my_album,
    get_my_albums,
    get_my_imports,
    get_parent_album_candidates,
    get_selectable_albums,
    run_curator_search,
    update_curator_album,
)
from ajapaik.ajapaik_curator.uploads import (
    CuratorUploadPhoto,
    CuratorUploadResult,
    upload_curator_photos,
)


class MyAlbumListItemSerializer(serializers.ModelSerializer):
    photo_count = serializers.IntegerField(
        source="photo_count_with_subalbums", read_only=True
    )

    class Meta:
        model = Album
        fields = ["id", "name", "photo_count"]
        read_only_fields = fields


class CuratorAlbumSerializer(serializers.ModelSerializer):
    photo_count = serializers.IntegerField(
        source="photo_count_with_subalbums", read_only=True
    )
    parent_album_id = serializers.IntegerField(
        source="subalbum_of_id", read_only=True, allow_null=True
    )

    class Meta:
        model = Album
        fields = [
            "id",
            "name",
            "description",
            "open",
            "is_public",
            "parent_album_id",
            "photo_count",
        ]
        read_only_fields = fields


class CuratorAlbumDetailSerializer(CuratorAlbumSerializer):
    parent_album_name = serializers.CharField(
        source="subalbum_of.name", read_only=True, allow_null=True, default=None
    )

    class Meta(CuratorAlbumSerializer.Meta):
        fields = [*CuratorAlbumSerializer.Meta.fields, "parent_album_name"]
        read_only_fields = fields


class MyImportSerializer(serializers.ModelSerializer):
    photo_count = serializers.IntegerField(source="photo_count_annotated", read_only=True)

    class Meta:
        model = Album
        fields = ["id", "name", "created", "photo_count"]
        read_only_fields = fields


class AlbumChoiceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Album
        fields = ["id", "name", "open"]
        read_only_fields = fields


class ParentAlbumCandidateQuerySerializer(serializers.Serializer):
    q = serializers.CharField(required=False, allow_blank=True, default="")
    exclude = serializers.ListField(child=serializers.IntegerField(), required=False, default=list)


class CuratorSearchParamsSerializer(DataclassSerializer):
    class Meta:
        dataclass = CuratorSearchParams
        extra_kwargs = {
            "full_search": {"max_length": 255, "allow_blank": True},
            "driver_page": {"min_value": 1},
        }


def _optional_text_fields(dataclass: type) -> dict[str, dict[str, Any]]:
    return {
        field.name: {"allow_blank": True}
        for field in dataclass_fields(dataclass)
        if field.type is str and field.default == ""
    }


class CuratorUploadPhotoSerializer(DataclassSerializer):
    class Meta:
        dataclass = CuratorUploadPhoto
        extra_kwargs = _optional_text_fields(CuratorUploadPhoto)

    def validate(self, attrs: Any) -> Any:
        photo = super().validate(attrs)
        # The upload service validates every photo with this form and stops at the first
        # invalid one, so reject the whole request up front instead.
        form = CuratorPhotoUploadForm(photo.to_form_data())
        if not form.is_valid():
            raise ValidationError(form.errors.get_json_data())
        return photo


class CuratorUploadRequestSerializer(serializers.Serializer):
    photos = CuratorUploadPhotoSerializer(many=True, allow_empty=False)
    album_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)
    auto_album_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    etera_token = serializers.CharField(required=False, allow_blank=True, allow_null=True, default=None)

    def validate_album_ids(self, album_ids: list[int]) -> list[int]:
        profile = self.context["request"].user.profile
        unique_ids = list(dict.fromkeys(album_ids))
        allowed = set(
            get_selectable_albums(profile).filter(pk__in=unique_ids).values_list("pk", flat=True)
        )
        if len(allowed) != len(unique_ids):
            raise ValidationError(_("You cannot add photos to some of the selected albums."))
        return unique_ids

    def validate_auto_album_id(self, auto_album_id: int | None) -> int | None:
        if auto_album_id is None:
            return None
        profile = self.context["request"].user.profile
        if not Album.objects.filter(pk=auto_album_id, profile=profile, atype=Album.AUTO).exists():
            raise ValidationError(_("Invalid import album."))
        return auto_album_id


class CuratorUploadResultSerializer(DataclassSerializer):
    class Meta:
        dataclass = CuratorUploadResult


class CuratorAlbumUpdateSerializer(serializers.Serializer):
    """Full replacement of editable fields; omitted optional fields are reset to defaults."""

    name = serializers.CharField(max_length=255)
    description = serializers.CharField(max_length=2047, allow_blank=True, default="")
    open = serializers.BooleanField(default=False)
    is_public = serializers.BooleanField(default=False)
    parent_album_id = serializers.IntegerField(allow_null=True, default=None)
    area_lat = serializers.FloatField(
        min_value=-85.05115, max_value=85, allow_null=True, default=None
    )
    area_lng = serializers.FloatField(
        min_value=-180, max_value=180, allow_null=True, default=None
    )


class CuratorAlbumUpdateResultSerializer(serializers.Serializer):
    album = CuratorAlbumSerializer(read_only=True)
    parent_changed = serializers.BooleanField(read_only=True)


class MyAlbumListView(V2APIMixin, ListAPIView):
    """Curated and person albums owned by the current user, newest first."""

    serializer_class = MyAlbumListItemSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> QuerySet[Album]:
        if getattr(self, "swagger_fake_view", False):
            return Album.objects.none()
        return get_my_albums(self.request.user.profile)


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
