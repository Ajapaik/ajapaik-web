from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ajapaik.ajapaik.iiif_utils import build_iiif_service_path, photo_transform_version
from ajapaik.ajapaik.models import Album, Licence, Photo, Profile, Source
from ajapaik.ajapaik.photo_service import PhotoDetail

SCENES = {Photo.INTERIOR: "interior", Photo.EXTERIOR: "exterior"}
VIEWPOINT_ELEVATIONS = {
    Photo.GROUND_LEVEL: "ground",
    Photo.RAISED: "raised",
    Photo.AERIAL: "aerial",
}
ALBUM_TYPES = {Album.CURATED: "curated", Album.COLLECTION: "collection"}


def _enum_field(values: dict[int, str]) -> serializers.ChoiceField:
    return serializers.ChoiceField(choices=list(values.values()), allow_null=True)


class ProfileLinkSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="user_id", read_only=True)
    display_name = serializers.CharField(source="get_display_name", read_only=True)
    profile_url = serializers.CharField(source="get_profile_url", read_only=True)

    class Meta:
        model = Profile
        fields = ["id", "display_name", "profile_url"]


class PhotoLinkSerializer(serializers.ModelSerializer):
    canonical_url = serializers.CharField(source="absolute_url", read_only=True)

    class Meta:
        model = Photo
        fields = ["id", "canonical_url"]


class MediaSerializer(serializers.Serializer):
    """The image of a photo, served through the IIIF 3.0 Image API.

    Flips, inversions and rotations are already applied to the stored image; ``version`` changes
    with them and should be appended to image URLs as ``?v=`` for cache busting.
    """

    iiif_service_url = serializers.SerializerMethodField()
    version = serializers.SerializerMethodField()
    width = serializers.IntegerField(allow_null=True, read_only=True)
    height = serializers.IntegerField(allow_null=True, read_only=True)
    aspect_ratio = serializers.SerializerMethodField()

    def get_iiif_service_url(self, photo: Photo) -> str:
        return build_iiif_service_path(photo)

    def get_version(self, photo: Photo) -> str:
        return photo_transform_version(photo)

    def get_aspect_ratio(self, photo: Photo) -> float | None:
        if photo.aspect_ratio is not None:
            return photo.aspect_ratio
        if photo.width and photo.height:
            return photo.width / photo.height
        return None


class AuthorSerializer(serializers.Serializer):
    name = serializers.CharField(source="author", allow_null=True, read_only=True)
    is_uploader = serializers.BooleanField(source="uploader_is_author", read_only=True)


class DatingSerializer(serializers.Serializer):
    text = serializers.CharField(source="date_text", allow_null=True, read_only=True)
    date = serializers.SerializerMethodField()

    def get_date(self, photo: Photo) -> str | None:
        return timezone.localtime(photo.date).date().isoformat() if photo.date else None


class LocationSerializer(serializers.Serializer):
    """Where the photo was taken. ``azimuth`` 0 is north; missing values are null."""

    lat = serializers.FloatField(allow_null=True, read_only=True)
    lon = serializers.FloatField(allow_null=True, read_only=True)
    azimuth = serializers.FloatField(allow_null=True, read_only=True)
    address = serializers.CharField(allow_null=True, read_only=True)
    confidence = serializers.FloatField(allow_null=True, read_only=True)
    azimuth_confidence = serializers.FloatField(allow_null=True, read_only=True)


class PersonSerializer(serializers.ModelSerializer):
    class Meta:
        model = Album
        fields = ["id", "name"]


class WorkSerializer(serializers.Serializer):
    """What the photo depicts and who made it."""

    title = serializers.CharField(source="photo.title", allow_null=True, read_only=True)
    display_text = serializers.CharField(source="photo.get_display_text", allow_null=True, read_only=True)
    description = serializers.CharField(source="photo.description", allow_null=True, read_only=True)
    description_original_language = serializers.CharField(
        source="photo.description_original_language", allow_null=True, read_only=True
    )
    author = AuthorSerializer(source="photo", read_only=True)
    dating = DatingSerializer(source="photo", read_only=True)
    location = LocationSerializer(source="photo", read_only=True)
    scene = serializers.SerializerMethodField()
    viewpoint_elevation = serializers.SerializerMethodField()
    keywords = serializers.CharField(source="photo.keywords", allow_null=True, read_only=True)
    people = PersonSerializer(many=True, read_only=True)

    @extend_schema_field(_enum_field(SCENES))
    def get_scene(self, detail: PhotoDetail) -> str | None:
        return SCENES.get(detail.photo.scene)

    @extend_schema_field(_enum_field(VIEWPOINT_ELEVATIONS))
    def get_viewpoint_elevation(self, detail: PhotoDetail) -> str | None:
        return VIEWPOINT_ELEVATIONS.get(detail.photo.viewpoint_elevation)


class SourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Source
        fields = ["id", "name", "description"]


class LicenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = Licence
        fields = ["id", "name", "url", "image_url"]


class SourceTextsSerializer(serializers.Serializer):
    """Texts as received from the source archive (MUIS)."""

    title = serializers.CharField(source="muis_title", allow_null=True, read_only=True)
    comment = serializers.CharField(source="muis_comment", allow_null=True, read_only=True)
    event_description_set_note = serializers.CharField(
        source="muis_event_description_set_note", allow_null=True, read_only=True
    )
    text_on_object = serializers.CharField(source="muis_text_on_object", allow_null=True, read_only=True)
    legends_and_descriptions = serializers.CharField(
        source="muis_legends_and_descriptions", allow_null=True, read_only=True
    )


class VideoStillSerializer(serializers.Serializer):
    video_id = serializers.IntegerField(read_only=True)
    timestamp_seconds = serializers.SerializerMethodField()

    def get_timestamp_seconds(self, photo: Photo) -> float:
        return (photo.video_timestamp or 0) / 1000


class ItemSerializer(serializers.Serializer):
    """This copy of the photo: where it comes from and under which licence."""

    source = SourceSerializer(source="photo.source", allow_null=True, read_only=True)
    source_key = serializers.CharField(source="photo.source_key", allow_null=True, read_only=True)
    source_url = serializers.CharField(source="photo.source_url", allow_null=True, read_only=True)
    licence = LicenceSerializer(source="photo.licence", allow_null=True, read_only=True)
    types = serializers.CharField(source="photo.types", allow_null=True, read_only=True)
    source_texts = SourceTextsSerializer(source="photo", read_only=True)
    reverse_side = PhotoLinkSerializer(allow_null=True, read_only=True)
    video = serializers.SerializerMethodField()

    @extend_schema_field(VideoStillSerializer(allow_null=True))
    def get_video(self, detail: PhotoDetail) -> dict[str, object] | None:
        photo = detail.photo
        return VideoStillSerializer(photo).data if photo.video_id else None


class PhotoAlbumSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()

    class Meta:
        model = Album
        fields = ["id", "name", "type"]

    @extend_schema_field(serializers.ChoiceField(choices=list(ALBUM_TYPES.values())))
    def get_type(self, album: Album) -> str:
        return ALBUM_TYPES[album.atype]


class PhotoStatsSerializer(serializers.ModelSerializer):
    class Meta:
        model = Photo
        fields = [
            "view_count",
            "like_count",
            "comment_count",
            "rephoto_count",
            "geotag_count",
            "dating_count",
            "transcription_count",
            "annotation_count",
        ]
        read_only_fields = fields


class PhotoViewerSerializer(serializers.Serializer):
    liked = serializers.BooleanField(read_only=True)
    loved = serializers.BooleanField(read_only=True)
    has_geotagged = serializers.BooleanField(read_only=True)


class PhotoDetailSerializer(serializers.Serializer):
    """Serializes ``ajapaik.photo_service.PhotoDetail``. ``viewer`` is null for anonymous visitors."""

    id = serializers.IntegerField(source="photo.id", read_only=True)
    canonical_url = serializers.CharField(source="photo.absolute_url", read_only=True)
    created_at = serializers.DateTimeField(source="photo.created", read_only=True)
    work = WorkSerializer(source="*", read_only=True)
    item = ItemSerializer(source="*", read_only=True)
    media = MediaSerializer(source="photo", read_only=True)
    uploader = ProfileLinkSerializer(source="photo.user", allow_null=True, read_only=True)
    albums = PhotoAlbumSerializer(many=True, read_only=True)
    stats = PhotoStatsSerializer(source="photo", read_only=True)
    viewer = PhotoViewerSerializer(allow_null=True, read_only=True)


class CameraSerializer(serializers.Serializer):
    """Where and how the phone was held when the rephoto was taken. Angles are in radians."""

    lat = serializers.FloatField(allow_null=True, read_only=True)
    lon = serializers.FloatField(allow_null=True, read_only=True)
    azimuth = serializers.FloatField(allow_null=True, read_only=True)
    gps_accuracy = serializers.FloatField(allow_null=True, read_only=True)
    gps_fix_age = serializers.FloatField(allow_null=True, read_only=True)
    yaw = serializers.FloatField(source="cam_yaw", allow_null=True, read_only=True)
    pitch = serializers.FloatField(source="cam_pitch", allow_null=True, read_only=True)
    roll = serializers.FloatField(source="cam_roll", allow_null=True, read_only=True)
    scale_factor = serializers.FloatField(source="cam_scale_factor", allow_null=True, read_only=True)


class RephotoSerializer(serializers.ModelSerializer):
    canonical_url = serializers.CharField(source="absolute_url", read_only=True)
    created_at = serializers.DateTimeField(source="created", read_only=True)
    captured_at = serializers.DateTimeField(source="date", allow_null=True, read_only=True)
    author = ProfileLinkSerializer(source="user", allow_null=True, read_only=True)
    licence = LicenceSerializer(allow_null=True, read_only=True)
    media = MediaSerializer(source="*", read_only=True)
    camera = CameraSerializer(source="*", read_only=True)

    class Meta:
        model = Photo
        fields = [
            "id",
            "canonical_url",
            "created_at",
            "captured_at",
            "author",
            "licence",
            "media",
            "camera",
        ]
