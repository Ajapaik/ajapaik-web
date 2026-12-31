from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ajapaik.ajapaik.api_v2.photos.serializers import GalleryPhotoSerializer, PhotoFilterQuerySerializer
from ajapaik.ajapaik.gallery_service import MAP_DEFAULT_LIMIT, MAP_MAX_LIMIT
from ajapaik.ajapaik.types import BoundingBox, GalleryQuery, MapPhotoQuery, MapPhotos

BOUNDING_BOX_FIELDS = ("sw_lat", "sw_lon", "ne_lat", "ne_lon")


class MapPhotoQuerySerializer(PhotoFilterQuerySerializer):
    """The visible map area as south-west and north-east corners, and the gallery filters and sorting.

    The sorting decides which photos are listed when more than ``limit`` photos are in the area.
    """

    sw_lat = serializers.FloatField(min_value=-85.05115, max_value=85)
    sw_lon = serializers.FloatField(min_value=-180, max_value=180)
    ne_lat = serializers.FloatField(min_value=-85.05115, max_value=85)
    ne_lon = serializers.FloatField(min_value=-180, max_value=180)
    limit = serializers.IntegerField(min_value=1, max_value=MAP_MAX_LIMIT, required=False, default=MAP_DEFAULT_LIMIT)

    def validate(self, attrs: dict) -> dict:
        if attrs["sw_lat"] > attrs["ne_lat"] or attrs["sw_lon"] > attrs["ne_lon"]:
            raise serializers.ValidationError(
                _("The south-west corner must be south and west of the north-east corner.")
            )
        return attrs

    def to_query(self) -> MapPhotoQuery:
        data = dict(self.validated_data)
        bounding_box = BoundingBox(**{field: data.pop(field) for field in BOUNDING_BOX_FIELDS})
        limit = data.pop("limit")
        return MapPhotoQuery(filters=GalleryQuery(**data), bounding_box=bounding_box, limit=limit)


class MapPaginationSerializer(serializers.Serializer):
    limit = serializers.IntegerField(read_only=True)
    total = serializers.IntegerField(read_only=True, help_text="All matching photos in the area, also those beyond limit.")


class MapPhotosSerializer(serializers.Serializer):
    """Serializes ``ajapaik.types.MapPhotos``."""

    results = serializers.SerializerMethodField()
    pagination = MapPaginationSerializer(source="*", read_only=True)

    @extend_schema_field(GalleryPhotoSerializer(many=True))
    def get_results(self, map_photos: MapPhotos) -> list[dict[str, object]]:
        return GalleryPhotoSerializer(
            map_photos.photos,
            many=True,
            context={
                "liked_photo_ids": map_photos.liked_photo_ids,
                "selected_photo_ids": self.context.get("selected_photo_ids", ()),
            },
        ).data
