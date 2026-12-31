from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ajapaik.ajapaik.api_v2.photos.serializers import ProfileLinkSerializer
from ajapaik.ajapaik.models import Transcription
from ajapaik.ajapaik.transcription_service import TranscriptionSubmissionStatus


class TranscriptionViewerSerializer(serializers.Serializer):
    confirmed = serializers.BooleanField(read_only=True)
    is_author = serializers.BooleanField(read_only=True)


class TranscriptionSerializer(serializers.ModelSerializer):
    """A transcription annotated by ``get_photo_transcriptions``. The context holds ``profile`` or None."""

    author = ProfileLinkSerializer(source="user", read_only=True)
    created_at = serializers.DateTimeField(source="created", read_only=True)
    modified_at = serializers.DateTimeField(source="modified", read_only=True)
    confirmation_count = serializers.IntegerField(
        read_only=True, help_text="Includes the author, who confirms their own text when submitting it."
    )
    viewer = serializers.SerializerMethodField(help_text="Null for anonymous visitors.")

    class Meta:
        model = Transcription
        fields = ["id", "text", "author", "created_at", "modified_at", "confirmation_count", "viewer"]

    @extend_schema_field(TranscriptionViewerSerializer(allow_null=True))
    def get_viewer(self, transcription: Transcription) -> dict[str, bool] | None:
        profile = self.context.get("profile")
        if profile is None:
            return None
        return {"confirmed": transcription.viewer_confirmed, "is_author": transcription.user_id == profile.pk}


class NewTranscriptionSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=5000)


class TranscriptionSubmissionSerializer(serializers.Serializer):
    """``confirmed_existing``: another user had submitted the same text, which was confirmed instead."""

    status = serializers.ChoiceField(choices=[status.value for status in TranscriptionSubmissionStatus], read_only=True)
    transcription = TranscriptionSerializer(read_only=True)
