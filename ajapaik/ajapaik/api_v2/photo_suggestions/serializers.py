from typing import Any

from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from ajapaik.ajapaik.api_v2.photos.serializers import SCENES, VIEWPOINT_ELEVATIONS, MediaSerializer
from ajapaik.ajapaik.photo_suggestion_service import (
    ROTATIONS,
    CategoryChanges,
    SuggestionResultStatus,
    TransformationChanges,
    to_iiif_rotation,
)

ROTATION_HELP = "Degrees clockwise, applied after mirroring, as in IIIF Image API 3."
FLIP_HELP = "Mirrored horizontally before rotating, as in IIIF Image API 3."


def _key_for(values: dict[int, str], name: str | None) -> int | None:
    if name is None:
        return None
    return next(key for key, value in values.items() if value == name)


class EnumNameField(serializers.ChoiceField):
    """A stored integer choice shown by its API name."""

    def __init__(self, names: dict[int, str], **kwargs: Any) -> None:
        self.names = names
        super().__init__(choices=list(names.values()), **kwargs)

    def to_representation(self, value: int) -> str | None:
        return self.names.get(value)


class IIIFRotationField(serializers.IntegerField):
    """A stored counter-clockwise rotation shown as IIIF clockwise degrees."""

    def to_representation(self, value: int) -> int | None:
        return to_iiif_rotation(value)


class SuggestionResultSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=[status.value for status in SuggestionResultStatus], read_only=True)
    consensus_follows_suggestion = serializers.BooleanField(read_only=True)
    points = serializers.IntegerField(read_only=True)


class SceneStateSerializer(serializers.Serializer):
    consensus = EnumNameField(SCENES, source="photo.scene", allow_null=True, read_only=True)
    mine = EnumNameField(SCENES, source="my_scene", allow_null=True, read_only=True)


class ViewpointElevationStateSerializer(serializers.Serializer):
    consensus = EnumNameField(VIEWPOINT_ELEVATIONS, source="photo.viewpoint_elevation", allow_null=True, read_only=True)
    mine = EnumNameField(VIEWPOINT_ELEVATIONS, source="my_viewpoint_elevation", allow_null=True, read_only=True)


class PhotoCategoriesSerializer(serializers.Serializer):
    """The majority view of all users and the current user's latest suggestion."""

    scene = SceneStateSerializer(source="*", read_only=True)
    viewpoint_elevation = ViewpointElevationStateSerializer(source="*", read_only=True)


class CategoryResultsSerializer(serializers.Serializer):
    scene = SuggestionResultSerializer(allow_null=True, read_only=True)
    viewpoint_elevation = SuggestionResultSerializer(allow_null=True, read_only=True)


class CategorySuggestionResultsSerializer(serializers.Serializer):
    scene = SceneStateSerializer(source="categories", read_only=True)
    viewpoint_elevation = ViewpointElevationStateSerializer(source="categories", read_only=True)
    results = CategoryResultsSerializer(source="*", read_only=True, help_text="Null for fields not sent.")


class CategoryChangesSerializer(serializers.Serializer):
    scene = serializers.ChoiceField(choices=list(SCENES.values()), required=False)
    viewpoint_elevation = serializers.ChoiceField(choices=list(VIEWPOINT_ELEVATIONS.values()), required=False)

    def validate(self, attrs: dict) -> dict:
        if not attrs:
            raise serializers.ValidationError(_("Give scene, viewpoint_elevation or both."))
        return attrs

    def to_changes(self) -> CategoryChanges:
        data = self.validated_data
        return CategoryChanges(
            scene=_key_for(SCENES, data.get("scene")),
            viewpoint_elevation=_key_for(VIEWPOINT_ELEVATIONS, data.get("viewpoint_elevation")),
        )


class FlipStateSerializer(serializers.Serializer):
    consensus = serializers.BooleanField(source="photo.flip", allow_null=True, read_only=True, help_text=FLIP_HELP)
    mine = serializers.BooleanField(source="my_flip", allow_null=True, read_only=True)


class InvertStateSerializer(serializers.Serializer):
    consensus = serializers.BooleanField(source="photo.invert", allow_null=True, read_only=True)
    mine = serializers.BooleanField(source="my_invert", allow_null=True, read_only=True)


class RotationStateSerializer(serializers.Serializer):
    consensus = IIIFRotationField(source="photo.rotated", allow_null=True, read_only=True, help_text=ROTATION_HELP)
    mine = IIIFRotationField(source="my_rotation", allow_null=True, read_only=True)


class PhotoTransformationsSerializer(serializers.Serializer):
    """Flip, invert and rotation applied to the stored image by majority, and the current user's latest suggestion."""

    flip = FlipStateSerializer(source="*", read_only=True)
    invert = InvertStateSerializer(source="*", read_only=True)
    rotation = RotationStateSerializer(source="*", read_only=True)
    media = MediaSerializer(source="photo", read_only=True)


class TransformationResultsSerializer(serializers.Serializer):
    flip = SuggestionResultSerializer(allow_null=True, read_only=True)
    invert = SuggestionResultSerializer(allow_null=True, read_only=True)
    rotation = SuggestionResultSerializer(allow_null=True, read_only=True)


class TransformationSuggestionResultsSerializer(serializers.Serializer):
    flip = FlipStateSerializer(source="transformations", read_only=True)
    invert = InvertStateSerializer(source="transformations", read_only=True)
    rotation = RotationStateSerializer(source="transformations", read_only=True)
    media = MediaSerializer(
        source="transformations.photo", read_only=True, help_text="The image after the change; reload it with the new version."
    )
    results = TransformationResultsSerializer(source="*", read_only=True, help_text="Null for fields not sent.")


class TransformationChangesSerializer(serializers.Serializer):
    """The wanted state of the image as in IIIF Image API 3, not a change relative to its current state.

    An omitted field keeps its current value, so sending only flip mirrors the image and keeps its rotation.
    """

    flip = serializers.BooleanField(required=False, help_text=FLIP_HELP)
    invert = serializers.BooleanField(required=False, help_text="Negative turned positive.")
    rotation = serializers.ChoiceField(choices=list(ROTATIONS), required=False, help_text=ROTATION_HELP)

    def validate(self, attrs: dict) -> dict:
        if not attrs:
            raise serializers.ValidationError(_("Give flip, invert, rotation or any of them together."))
        return attrs

    def to_changes(self) -> TransformationChanges:
        data = self.validated_data
        return TransformationChanges(flip=data.get("flip"), invert=data.get("invert"), rotation=data.get("rotation"))
