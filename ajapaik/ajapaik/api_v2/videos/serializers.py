from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from ajapaik.ajapaik.api_v2.photos.serializers import SourceSerializer
from ajapaik.ajapaik.models import Album, Video
from ajapaik.ajapaik_curator.services import get_selectable_albums


class VideoSerializer(serializers.ModelSerializer):
    source = SourceSerializer(allow_null=True, read_only=True)
    file_url = serializers.SerializerMethodField()
    cover_image_url = serializers.SerializerMethodField()

    class Meta:
        model = Video
        fields = [
            "id",
            "name",
            "author",
            "date",
            "source",
            "source_key",
            "source_url",
            "file_url",
            "width",
            "height",
            "cover_image_url",
        ]
        read_only_fields = fields

    def get_file_url(self, video: Video) -> str | None:
        return video.file.url if video.file else None

    def get_cover_image_url(self, video: Video) -> str | None:
        return video.cover_image.url if video.cover_image else None


class NewVideoStillSerializer(serializers.Serializer):
    """Needs ``profile`` in the context to check the album."""

    album_id = serializers.IntegerField(
        min_value=1, help_text="A curated album the user may add photos to; the still is added to it."
    )
    timestamp_ms = serializers.IntegerField(min_value=0, help_text="Time of the frame from the start of the video.")

    def validate_album_id(self, album_id: int) -> Album:
        album = get_selectable_albums(self.context["profile"]).filter(pk=album_id, atype=Album.CURATED).first()
        if album is None:
            raise serializers.ValidationError(
                _("You cannot add photos to these albums: %(ids)s") % {"ids": str(album_id)}
            )
        return album
