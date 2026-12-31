from dataclasses import fields as dataclass_fields
from typing import Any

from django.utils.translation import gettext as _
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework_dataclasses.serializers import DataclassSerializer

from ajapaik.ajapaik.forms import CuratorPhotoUploadForm
from ajapaik.ajapaik.models import Album
from ajapaik.ajapaik_curator.services import CuratorAlbumChanges, CuratorSearchParams, get_selectable_albums
from ajapaik.ajapaik_curator.uploads import CuratorUploadPhoto, CuratorUploadResult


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


CREATABLE_ALBUM_TYPE_NAMES = {Album.CURATED: "curated", Album.PERSON: "person"}


class CuratorAlbumCreateSerializer(CuratorAlbumUpdateSerializer):
    type = serializers.ChoiceField(
        choices=list(CREATABLE_ALBUM_TYPE_NAMES.values()),
        default="curated",
        help_text="A person album collects photos of one person; a curated album anything else.",
    )

    def to_album_type(self) -> int:
        name = self.validated_data["type"]
        return next(atype for atype, each in CREATABLE_ALBUM_TYPE_NAMES.items() if each == name)

    def to_changes(self) -> CuratorAlbumChanges:
        data = {key: value for key, value in self.validated_data.items() if key != "type"}
        return CuratorAlbumChanges(**data)


class CuratorAlbumUpdateResultSerializer(serializers.Serializer):
    album = CuratorAlbumSerializer(read_only=True)
    parent_changed = serializers.BooleanField(read_only=True)
