from rest_framework import serializers

from ajapaik.ajapaik.album_service import ALBUM_LIST_TYPES, ALBUM_MAX_PAGE_SIZE
from ajapaik.ajapaik.api_v2.photos.serializers import GalleryPaginationSerializer, MediaSerializer
from ajapaik.ajapaik.models import Album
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


class AlbumPageSerializer(serializers.Serializer):
    """Serializes ``ajapaik.types.AlbumPage``."""

    results = AlbumCardSerializer(source="albums", many=True, read_only=True)
    pagination = GalleryPaginationSerializer(source="*", read_only=True)
