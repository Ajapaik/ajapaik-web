from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ajapaik.ajapaik.api_v2.photos.serializers import ProfileLinkSerializer
from ajapaik.ajapaik.models import GeoTag, Photo
from ajapaik.ajapaik_geotags.services import GeotagResult

GEOTAG_ORIGINS = {
    GeoTag.GAME: "game",
    GeoTag.MAP_VIEW: "map_view",
    GeoTag.GALLERY: "gallery",
    GeoTag.PERMALINK: "permalink",
    GeoTag.SOURCE: "source",
    GeoTag.REPHOTO: "rephoto",
}
GEOTAG_TYPES = {
    GeoTag.MAP: "map",
    GeoTag.EXIF: "exif",
    GeoTag.GPS: "gps",
    GeoTag.CONFIRMATION: "confirmation",
    GeoTag.STREETVIEW: "streetview",
    GeoTag.SOURCE_GEOTAG: "source_geotag",
    GeoTag.ANDROIDAPP: "android_app",
}
GEOTAG_MAP_TYPES = {
    GeoTag.GOOGLE_MAP: "google_map",
    GeoTag.GOOGLE_SATELLITE: "google_satellite",
    GeoTag.OPEN_STREETMAP: "open_street_map",
    GeoTag.JUKS: "old_maps",
    GeoTag.NO_MAP: "no_map",
}
# Users can submit map and Street View geotags; the other types come from imports and confirmations.
SUBMITTABLE_GEOTAG_TYPES = {GeoTag.MAP: "map", GeoTag.STREETVIEW: "streetview"}
SUBMITTABLE_GEOTAG_ORIGINS = {
    GeoTag.GAME: "game",
    GeoTag.MAP_VIEW: "map_view",
    GeoTag.GALLERY: "gallery",
    GeoTag.PERMALINK: "permalink",
}

MIN_LAT = -85.05115
MAX_LAT = 85


def _key_for(values: dict[int, str], name: str) -> int:
    return next(key for key, value in values.items() if value == name)


class PointSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=MIN_LAT, max_value=MAX_LAT)
    lon = serializers.FloatField(min_value=-180, max_value=180)


class NewGeotagSerializer(serializers.Serializer):
    """A geotag suggested by the current user. ``azimuth`` is in degrees, 0 is north."""

    lat = serializers.FloatField(min_value=MIN_LAT, max_value=MAX_LAT)
    lon = serializers.FloatField(min_value=-180, max_value=180)
    azimuth = serializers.FloatField(min_value=0, max_value=360, required=False, allow_null=True, default=None)
    azimuth_line_end = PointSerializer(required=False, allow_null=True, default=None)
    origin = serializers.ChoiceField(choices=list(SUBMITTABLE_GEOTAG_ORIGINS.values()))
    type = serializers.ChoiceField(choices=list(SUBMITTABLE_GEOTAG_TYPES.values()), default="map")
    map_type = serializers.ChoiceField(choices=list(GEOTAG_MAP_TYPES.values()), default="open_street_map")
    zoom_level = serializers.IntegerField(min_value=0, required=False, allow_null=True, default=None)
    hint_used = serializers.BooleanField(default=False)
    photo_flipped = serializers.BooleanField(
        default=False, help_text="The user flipped the photo horizontally, which also suggests flipping it."
    )

    def to_geotag(self, photo: Photo) -> GeoTag:
        data = self.validated_data
        line_end = data["azimuth_line_end"] or {}
        return GeoTag(
            photo=photo,
            lat=data["lat"],
            lon=data["lon"],
            azimuth=data["azimuth"],
            azimuth_line_end_lat=line_end.get("lat"),
            azimuth_line_end_lon=line_end.get("lon"),
            origin=_key_for(SUBMITTABLE_GEOTAG_ORIGINS, data["origin"]),
            type=_key_for(SUBMITTABLE_GEOTAG_TYPES, data["type"]),
            map_type=_key_for(GEOTAG_MAP_TYPES, data["map_type"]),
            zoom_level=data["zoom_level"],
            hint_used=data["hint_used"],
            photo_flipped=data["photo_flipped"],
        )


class GeotagLocationSerializer(serializers.Serializer):
    lat = serializers.FloatField(read_only=True)
    lon = serializers.FloatField(read_only=True)
    azimuth = serializers.FloatField(allow_null=True, read_only=True)
    is_correct = serializers.BooleanField(
        read_only=True, help_text="The location is part of the photo's estimated location."
    )
    azimuth_correct = serializers.BooleanField(
        read_only=True, help_text="The azimuth is part of the photo's estimated azimuth."
    )


class GeotagSerializer(serializers.ModelSerializer):
    created_at = serializers.DateTimeField(source="created", read_only=True)
    location = GeotagLocationSerializer(source="*", read_only=True)
    author = ProfileLinkSerializer(source="user", allow_null=True, read_only=True)
    origin = serializers.SerializerMethodField()
    type = serializers.SerializerMethodField()

    class Meta:
        model = GeoTag
        fields = ["id", "created_at", "location", "author", "origin", "type"]

    def get_origin(self, geotag: GeoTag) -> str | None:
        return GEOTAG_ORIGINS.get(geotag.origin)

    def get_type(self, geotag: GeoTag) -> str | None:
        return GEOTAG_TYPES.get(geotag.type)


class EstimatedLocationSerializer(serializers.Serializer):
    lat = serializers.FloatField(source="estimated_lat", allow_null=True, read_only=True)
    lon = serializers.FloatField(source="estimated_lon", allow_null=True, read_only=True)
    azimuth = serializers.FloatField(source="estimated_azimuth", allow_null=True, read_only=True)


class FlipSuggestionSerializer(serializers.Serializer):
    successful = serializers.BooleanField(source="was_flip_successful", read_only=True)
    message = serializers.CharField(source="flip_response", read_only=True)


class GeotagResultSerializer(serializers.Serializer):
    geotag = GeotagSerializer(read_only=True)
    points = serializers.IntegerField(read_only=True)
    photo_location = EstimatedLocationSerializer(
        source="*", read_only=True, help_text="The photo's location estimated from all geotags."
    )
    geotagger_count = serializers.IntegerField(read_only=True)
    feedback_message = serializers.CharField(read_only=True)
    flip = serializers.SerializerMethodField()

    @extend_schema_field(FlipSuggestionSerializer(allow_null=True))
    def get_flip(self, result: GeotagResult) -> dict | None:
        if result.was_flip_successful is None:
            return None
        return FlipSuggestionSerializer(result).data


class GeotagConfirmationSerializer(serializers.Serializer):
    geotagger_count = serializers.IntegerField(read_only=True)
