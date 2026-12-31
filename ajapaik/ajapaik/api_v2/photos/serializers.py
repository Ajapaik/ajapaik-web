from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ajapaik.ajapaik.album_service import visible_albums
from ajapaik.ajapaik.gallery_service import (
    GALLERY_MAX_PAGE_SIZE,
    GALLERY_ORIENTATIONS,
    GALLERY_SCENES,
    GALLERY_SORTS,
    GALLERY_VIEWPOINT_ELEVATIONS,
)
from ajapaik.ajapaik.iiif_utils import build_iiif_service_path, photo_transform_version
from ajapaik.ajapaik.models import Album, Licence, Photo, Profile, Source
from ajapaik.ajapaik.photo_service import LIKE_LEVEL, LOVE_LEVEL, PhotoDetail
from ajapaik.ajapaik.types import GalleryPage, GalleryQuery
from ajapaik.ajapaik_curator.services import get_selectable_albums
from ajapaik.ajapaik_upload.rephoto.services import RephotoUpload

LIKE_LEVELS = {"like": LIKE_LEVEL, "love": LOVE_LEVEL}

SCENES = {Photo.INTERIOR: "interior", Photo.EXTERIOR: "exterior"}
VIEWPOINT_ELEVATIONS = {
    Photo.GROUND_LEVEL: "ground",
    Photo.RAISED: "raised",
    Photo.AERIAL: "aerial",
}
ALBUM_TYPES = {Album.CURATED: "curated", Album.COLLECTION: "collection"}
SCENE_CHOICES = list(SCENES.values())
VIEWPOINT_ELEVATION_CHOICES = list(VIEWPOINT_ELEVATIONS.values())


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
    selected = serializers.BooleanField(read_only=True, help_text="In the current user's photo selection.")


class PhotoLikeRequestSerializer(serializers.Serializer):
    level = serializers.ChoiceField(choices=list(LIKE_LEVELS))


class PhotoLikeSerializer(serializers.Serializer):
    """Serializes ``ajapaik.photo_service.PhotoLikeState``; ``like_count`` counts a love twice."""

    liked = serializers.BooleanField(read_only=True)
    loved = serializers.BooleanField(read_only=True)
    like_count = serializers.IntegerField(read_only=True)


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


class NewPhotoSerializer(serializers.Serializer):
    """A historic photo upload (multipart); needs ``profile`` in the context to check the albums.

    A photo uploaded by its author is credited to the uploader under CC BY 4.0; ``author`` and
    ``licence_id`` are then ignored.
    """

    image = serializers.ImageField()
    description = serializers.CharField()
    uploader_is_author = serializers.BooleanField(required=False, default=False)
    author = serializers.CharField(
        max_length=Photo._meta.get_field("author").max_length, required=False, allow_blank=True, default=""
    )
    licence_id = serializers.PrimaryKeyRelatedField(
        queryset=Licence.objects.filter(is_public=True), required=False, allow_null=True, default=None
    )
    album_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        min_length=1,
        help_text="The user's own albums, public albums and open albums; not import albums.",
    )

    def validate_album_ids(self, album_ids: list[int]) -> list[Album]:
        return get_selectable_albums_or_error(self.context["profile"], album_ids)

    def validate(self, attrs: dict) -> dict:
        if not attrs["uploader_is_author"] and attrs["licence_id"] is None:
            raise serializers.ValidationError({"licence_id": [_("Choose a licence, unless you are the author.")]})
        return attrs

    def to_photo(self) -> Photo:
        data = self.validated_data
        return Photo(
            image=data["image"],
            description=data["description"],
            uploader_is_author=data["uploader_is_author"],
            author=data["author"] or None,
            licence=data["licence_id"],
        )


class NewRephotoSerializer(serializers.Serializer):
    """A rephoto upload (multipart). Camera angles are as reported by the device."""

    image = serializers.ImageField()
    cropped_image = serializers.ImageField(
        required=False, default=None, help_text="The rephoto cropped to match the original; replaces scale_factor."
    )
    lat = serializers.FloatField(min_value=-85.05115, max_value=85, required=False, default=None)
    lon = serializers.FloatField(min_value=-180, max_value=180, required=False, default=None)
    yaw = serializers.FloatField(required=False, default=None)
    pitch = serializers.FloatField(required=False, default=None)
    roll = serializers.FloatField(required=False, default=None)
    gps_accuracy = serializers.FloatField(min_value=0, required=False, default=None, help_text="Metres.")
    scale_factor = serializers.FloatField(min_value=0, required=False, default=None)
    overlay_flipped = serializers.BooleanField(
        required=False, default=False, help_text="The original was mirrored while rephotographing."
    )
    description = serializers.CharField(required=False, default=None, allow_blank=True)
    date_text = serializers.CharField(max_length=255, required=False, default=None)
    captured_at = serializers.DateTimeField(required=False, default=None)
    client_upload_id = serializers.CharField(
        max_length=255,
        required=False,
        default=None,
        help_text="Client-generated id; retrying an upload with the same id returns the rephoto created first.",
    )

    def validate(self, attrs: dict) -> dict:
        if (attrs["lat"] is None) != (attrs["lon"] is None):
            raise serializers.ValidationError(_("Give both latitude and longitude, or neither."))
        return attrs

    def to_upload(self) -> RephotoUpload:
        data = self.validated_data
        return RephotoUpload(
            image=data["image"],
            cropped_image=data["cropped_image"],
            lat=data["lat"],
            lon=data["lon"],
            yaw=data["yaw"],
            pitch=data["pitch"],
            roll=data["roll"],
            gps_accuracy=data["gps_accuracy"],
            scale_factor=data["scale_factor"],
            description=data["description"],
            date_text=data["date_text"],
            date_taken=data["captured_at"],
        )


def get_selectable_albums_or_error(profile: Profile, album_ids: list[int]) -> list[Album]:
    """The albums, in the given order without duplicates, if the profile may add photos to all of them."""
    albums = get_selectable_albums(profile).in_bulk(album_ids)
    unknown = set(album_ids) - set(albums)
    if unknown:
        raise serializers.ValidationError(
            _("You cannot add photos to these albums: %(ids)s")
            % {"ids": ", ".join(str(album_id) for album_id in sorted(unknown))}
        )
    return [albums[album_id] for album_id in dict.fromkeys(album_ids)]


def validate_visible_album(serializer: serializers.Serializer, album: Album | None) -> Album | None:
    """Validates the ``album`` field: the context's ``profile``, the registered viewer or None, must see it."""
    profile = serializer.context.get("profile")
    if album is not None and not Album.objects.filter(visible_albums(profile), pk=album.pk).exists():
        # The same error as for an unknown id, so private albums do not reveal that they exist.
        field = serializer.fields["album"]
        raise serializers.ValidationError(field.error_messages["does_not_exist"].format(pk_value=album.pk))
    return album


class PhotoFilterQuerySerializer(serializers.Serializer):
    """Filters and sorting shared by the gallery and the map; all optional.

    The context holds ``profile``, the registered viewer or None, to check that the viewer may see ``album``.
    """

    q = serializers.CharField(max_length=255, required=False, default="")
    album = serializers.PrimaryKeyRelatedField(queryset=Album.objects.all(), required=False, default=None)
    rephotos_by = serializers.PrimaryKeyRelatedField(
        queryset=Profile.objects.all(), required=False, default=None, help_text="User id."
    )
    liked_only = serializers.BooleanField(required=False, default=False)
    sort = serializers.ChoiceField(choices=list(GALLERY_SORTS), required=False, default="added")
    reverse = serializers.BooleanField(required=False, default=False)
    lat = serializers.FloatField(min_value=-85.05115, max_value=85, required=False, default=None)
    lon = serializers.FloatField(min_value=-180, max_value=180, required=False, default=None)
    scene = serializers.ChoiceField(choices=GALLERY_SCENES, required=False, default=None)
    viewpoint_elevation = serializers.ChoiceField(
        choices=GALLERY_VIEWPOINT_ELEVATIONS, required=False, default=None
    )
    orientation = serializers.ChoiceField(choices=GALLERY_ORIENTATIONS, required=False, default=None)
    has_people = serializers.BooleanField(required=False, default=False)
    backsides_only = serializers.BooleanField(required=False, default=False)
    not_geotagged = serializers.BooleanField(required=False, default=False)
    high_quality = serializers.BooleanField(required=False, default=False)
    date_from = serializers.DateField(required=False, default=None)
    date_to = serializers.DateField(required=False, default=None)

    def validate_album(self, album: Album | None) -> Album | None:
        return validate_visible_album(self, album)


class GalleryQuerySerializer(PhotoFilterQuerySerializer):
    """Query parameters of the gallery; all optional."""

    page = serializers.IntegerField(min_value=1, required=False, default=1)
    page_size = serializers.IntegerField(
        min_value=1, max_value=GALLERY_MAX_PAGE_SIZE, required=False, default=None
    )

    def to_query(self) -> GalleryQuery:
        return GalleryQuery(**self.validated_data)


class GalleryPhotoWorkSerializer(serializers.Serializer):
    display_text = serializers.CharField(source="get_display_text", allow_null=True, read_only=True)
    author = AuthorSerializer(source="*", read_only=True)
    dating = DatingSerializer(source="*", read_only=True)
    location = LocationSerializer(source="*", read_only=True)


class GalleryPhotoViewerSerializer(serializers.Serializer):
    liked = serializers.BooleanField(read_only=True)
    selected = serializers.BooleanField(read_only=True, help_text="In the current user's photo selection.")


class GalleryPhotoSerializer(serializers.ModelSerializer):
    """A photo card in the gallery. ``viewer`` is null for anonymous visitors.

    The context holds ``liked_photo_ids`` (None for anonymous visitors) and optionally ``selected_photo_ids``.
    """

    canonical_url = serializers.CharField(source="absolute_url", read_only=True)
    work = GalleryPhotoWorkSerializer(source="*", read_only=True)
    media = MediaSerializer(source="*", read_only=True)
    stats = PhotoStatsSerializer(source="*", read_only=True)
    viewer = serializers.SerializerMethodField()

    class Meta:
        model = Photo
        fields = ["id", "canonical_url", "work", "media", "stats", "viewer"]

    @extend_schema_field(GalleryPhotoViewerSerializer(allow_null=True))
    def get_viewer(self, photo: Photo) -> dict[str, bool] | None:
        liked_photo_ids = self.context.get("liked_photo_ids")
        if liked_photo_ids is None:
            return None
        return {"liked": photo.id in liked_photo_ids, "selected": photo.id in self.context.get("selected_photo_ids", ())}


class GalleryPaginationSerializer(serializers.Serializer):
    page = serializers.IntegerField(read_only=True)
    page_size = serializers.IntegerField(read_only=True)
    max_page = serializers.IntegerField(read_only=True)
    total = serializers.IntegerField(read_only=True)


class AlbumLinkSerializer(serializers.ModelSerializer):
    class Meta:
        model = Album
        fields = ["id", "name"]


class RephotographerSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    display_name = serializers.CharField(source="name", read_only=True)


class GalleryPageSerializer(serializers.Serializer):
    """Serializes ``ajapaik.types.GalleryPage``; ``album`` and ``rephotos_by`` echo the active filters."""

    results = serializers.SerializerMethodField()
    pagination = GalleryPaginationSerializer(source="*", read_only=True)
    album = AlbumLinkSerializer(allow_null=True, read_only=True)
    rephotos_by = RephotographerSerializer(allow_null=True, read_only=True)

    @extend_schema_field(GalleryPhotoSerializer(many=True))
    def get_results(self, page: GalleryPage) -> list[dict[str, object]]:
        return GalleryPhotoSerializer(
            page.photos,
            many=True,
            context={
                "liked_photo_ids": page.liked_photo_ids,
                "selected_photo_ids": self.context.get("selected_photo_ids", ()),
            },
        ).data
