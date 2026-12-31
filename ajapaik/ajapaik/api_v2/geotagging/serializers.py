from django.utils.translation import gettext as _
from rest_framework import serializers
from rest_framework_dataclasses.serializers import DataclassSerializer

from ajapaik.ajapaik.api_v2.photos.serializers import PhotoDetailSerializer, validate_visible_album
from ajapaik.ajapaik.models import Album, Area
from ajapaik.ajapaik_geotags.services import GeotaggingState

DIFFICULTY_LEVELS = (1, 2, 3)


class NextPhotoQuerySerializer(serializers.Serializer):
    """Limits the game to an album, including its subalbums, or to an area; both are optional.

    The context holds ``profile``, the viewer, to check that the viewer may see ``album``.
    """

    album = serializers.PrimaryKeyRelatedField(queryset=Album.objects.all(), required=False, default=None)
    area = serializers.PrimaryKeyRelatedField(queryset=Area.objects.all(), required=False, default=None)

    def validate_album(self, album: Album | None) -> Album | None:
        return validate_visible_album(self, album)

    def validate(self, attrs: dict) -> dict:
        if attrs["album"] is not None and attrs["area"] is not None:
            raise serializers.ValidationError(_("Give an album or an area, not both."))
        return attrs


class GeotaggingStateSerializer(DataclassSerializer):
    class Meta:
        dataclass = GeotaggingState


class GeotaggingProgressSerializer(serializers.Serializer):
    user_seen_all = serializers.BooleanField(
        read_only=True, help_text="The user has geotagged or skipped every photo; this one is shown again."
    )
    nothing_more_to_show = serializers.BooleanField(
        read_only=True,
        help_text="Not even photos skipped in earlier sessions or without a correct geotag from the user are left.",
    )


class NextPhotoToGeotagSerializer(serializers.Serializer):
    """The next photo of the geotagging game; ``photo`` and ``geotagging`` are null when there are no photos."""

    photo = PhotoDetailSerializer(allow_null=True, read_only=True)
    geotagging = GeotaggingStateSerializer(allow_null=True, read_only=True)
    progress = GeotaggingProgressSerializer(read_only=True)


class DifficultyFeedbackRequestSerializer(serializers.Serializer):
    level = serializers.ChoiceField(
        choices=list(DIFFICULTY_LEVELS), help_text="How much the depicted location has changed: 1 a little, 3 a lot."
    )


class DifficultyFeedbackSerializer(serializers.Serializer):
    level = serializers.IntegerField(read_only=True)
    suggestion_level = serializers.FloatField(
        source="photo.suggestion_level", read_only=True, help_text="The photo's average difficulty, weighed by trust."
    )
