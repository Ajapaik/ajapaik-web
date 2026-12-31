from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework_dataclasses.serializers import DataclassSerializer

from ajapaik.ajapaik.album_service import ALBUM_LIST_TYPES, ALBUM_MAX_PAGE_SIZE, AlbumDetail, AlbumPhotoAdditions
from ajapaik.ajapaik.api_v2.photos.serializers import (
    AlbumLinkSerializer,
    GalleryPaginationSerializer,
    MediaSerializer,
    ProfileLinkSerializer,
)
from ajapaik.ajapaik.models import Album, Photo
from ajapaik.ajapaik_curator.services import get_selectable_albums
from ajapaik.ajapaik.types import AlbumListQuery

ALBUM_TYPE_NAMES = {
    Album.CURATED: "curated",
    Album.FAVORITES: "favorites",
    Album.AUTO: "auto",
    Album.PERSON: "person",
    Album.COLLECTION: "collection",
}


class AlbumListQuerySerializer(serializers.Serializer):
    """Query parameters of the album list; all optional."""

    q = serializers.CharField(max_length=255, required=False, default="")
    type = serializers.ChoiceField(
        choices=list(ALBUM_LIST_TYPES),
        required=False,
        default=None,
        help_text="Only albums of this type; by default public curated, collection and person albums.",
    )
    page = serializers.IntegerField(min_value=1, required=False, default=1)
    page_size = serializers.IntegerField(min_value=1, max_value=ALBUM_MAX_PAGE_SIZE, required=False, default=None)

    def to_query(self) -> AlbumListQuery:
        data = self.validated_data
        return AlbumListQuery(q=data["q"], album_type=data["type"], page=data["page"], page_size=data["page_size"])


class AlbumCoverSerializer(serializers.Serializer):
    photo_id = serializers.IntegerField(source="id", read_only=True)
    media = MediaSerializer(source="*", read_only=True)


class AlbumStatsSerializer(serializers.Serializer):
    """Counts including subalbums."""

    photos = serializers.IntegerField(source="photo_count_with_subalbums", read_only=True)
    geotagged_photos = serializers.IntegerField(source="geotagged_photo_count_with_subalbums", read_only=True)
    rephotos = serializers.IntegerField(source="rephoto_count_with_subalbums", read_only=True)
    comments = serializers.IntegerField(source="comments_count_with_subalbums", read_only=True)


class AlbumCardSerializer(serializers.ModelSerializer):
    type = serializers.SerializerMethodField()
    film_stills = serializers.BooleanField(source="is_film_still_album", read_only=True)
    cover = AlbumCoverSerializer(source="cover_photo", allow_null=True, read_only=True)
    stats = AlbumStatsSerializer(source="*", read_only=True)

    class Meta:
        model = Album
        fields = ["id", "name", "type", "film_stills", "cover", "stats"]

    def get_type(self, album: Album) -> str | None:
        return ALBUM_TYPE_NAMES.get(album.atype)


class AlbumLocationSerializer(serializers.Serializer):
    lat = serializers.FloatField(read_only=True)
    lon = serializers.FloatField(read_only=True)


class AlbumDetailStatsSerializer(serializers.Serializer):
    """Counts including subalbums; the contributor counts include only curated and person subalbums."""

    photos = serializers.IntegerField(source="album.photo_count_with_subalbums", read_only=True)
    geotagged_photos = serializers.IntegerField(source="album.geotagged_photo_count_with_subalbums", read_only=True)
    rephotos = serializers.IntegerField(source="album.rephoto_count_with_subalbums", read_only=True)
    comments = serializers.IntegerField(source="album.comments_count_with_subalbums", read_only=True)
    geotaggers = serializers.IntegerField(source="geotagger_count", read_only=True)
    rephotographers = serializers.IntegerField(source="rephotographer_count", read_only=True)
    rephotographed_photos = serializers.IntegerField(source="rephotographed_photo_count", read_only=True)
    similar_photos = serializers.IntegerField(source="album.similar_photo_count_with_subalbums", read_only=True)
    confirmed_similar_photos = serializers.IntegerField(
        source="album.confirmed_similar_photo_count_with_subalbums", read_only=True
    )


class AlbumViewerSerializer(serializers.Serializer):
    geotagged_photos = serializers.IntegerField(source="geotagged_photo_count", read_only=True)
    rephotos = serializers.IntegerField(source="rephoto_count", read_only=True)
    rephotographed_photos = serializers.IntegerField(source="rephotographed_photo_count", read_only=True)


class AlbumDetailSerializer(serializers.Serializer):
    """Serializes ``ajapaik.album_service.AlbumDetail``. ``viewer`` is null for anonymous visitors."""

    id = serializers.IntegerField(source="album.id", read_only=True)
    name = serializers.CharField(source="album.name", read_only=True)
    description = serializers.CharField(source="album.description", allow_null=True, read_only=True)
    type = serializers.SerializerMethodField()
    film_stills = serializers.BooleanField(source="album.is_film_still_album", read_only=True)
    cover = AlbumCoverSerializer(source="album.cover_photo", allow_null=True, read_only=True)
    location = serializers.SerializerMethodField()
    curators = ProfileLinkSerializer(many=True, read_only=True, help_text="Empty for albums curated by Ajapaik.")
    stats = AlbumDetailStatsSerializer(source="*", read_only=True)
    nearby_albums = AlbumLinkSerializer(many=True, read_only=True)
    viewer = AlbumViewerSerializer(allow_null=True, read_only=True)

    def get_type(self, detail: AlbumDetail) -> str | None:
        return ALBUM_TYPE_NAMES.get(detail.album.atype)

    @extend_schema_field(AlbumLocationSerializer(allow_null=True))
    def get_location(self, detail: AlbumDetail) -> dict[str, float] | None:
        if detail.album.lat is None or detail.album.lon is None:
            return None
        return {"lat": detail.album.lat, "lon": detail.album.lon}


class AlbumPageSerializer(serializers.Serializer):
    """Serializes ``ajapaik.types.AlbumPage``."""

    results = AlbumCardSerializer(source="albums", many=True, read_only=True)
    pagination = GalleryPaginationSerializer(source="*", read_only=True)


MAX_ALBUMS_PER_ADDITION = 50
MAX_PHOTOS_PER_ADDITION = 10000


def _unknown_ids_error(unknown: set[int]) -> serializers.ValidationError:
    return serializers.ValidationError(
        _("Unknown photo ids: %(ids)s") % {"ids": ", ".join(str(photo_id) for photo_id in sorted(unknown))}
    )


class AlbumPhotoAdditionRequestSerializer(serializers.Serializer):
    """Photos to add to albums; needs ``profile`` in the context to check which albums the user may add to."""

    album_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        min_length=1,
        max_length=MAX_ALBUMS_PER_ADDITION,
        help_text="The user's own albums, public albums and open albums; not import albums.",
    )
    photo_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), min_length=1, max_length=MAX_PHOTOS_PER_ADDITION
    )

    def validate_album_ids(self, album_ids: list[int]) -> list[Album]:
        albums = get_selectable_albums(self.context["profile"]).in_bulk(album_ids)
        unknown = set(album_ids) - set(albums)
        if unknown:
            raise serializers.ValidationError(
                _("You cannot add photos to these albums: %(ids)s")
                % {"ids": ", ".join(str(album_id) for album_id in sorted(unknown))}
            )
        return [albums[album_id] for album_id in dict.fromkeys(album_ids)]

    def validate_photo_ids(self, photo_ids: list[int]) -> list[int]:
        unknown = set(photo_ids) - set(Photo.objects.filter(pk__in=photo_ids).values_list("pk", flat=True))
        if unknown:
            raise _unknown_ids_error(unknown)
        return photo_ids


class AlbumPhotoAdditionsSerializer(DataclassSerializer):
    """``added_count`` counts new album links; photos already in an album are skipped."""

    albums = AlbumLinkSerializer(many=True, read_only=True)

    class Meta:
        dataclass = AlbumPhotoAdditions

