from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ajapaik.ajapaik.api_v2.photos.serializers import GalleryPhotoSerializer
from ajapaik.ajapaik.models import ImageSimilarity, Photo

SIMILARITY_TYPES = {
    ImageSimilarity.DIFFERENT: "different",
    ImageSimilarity.SIMILAR: "similar",
    ImageSimilarity.DUPLICATE: "duplicate",
}
MAX_PHOTOS_PER_REVIEW = 10


@extend_schema_field(serializers.ChoiceField(choices=list(SIMILARITY_TYPES.values()), allow_null=True))
class SimilarityTypeField(serializers.Field):
    """The similarity type by name; null until someone has reviewed a pair found automatically."""

    def to_representation(self, value: int | None) -> str | None:
        return SIMILARITY_TYPES.get(value) if value is not None else None


class SimilarPhotoSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    photo = GalleryPhotoSerializer(source="to_photo", read_only=True)
    similarity_type = SimilarityTypeField(read_only=True)
    confirmed = serializers.BooleanField(read_only=True)


class SimilarPhotoPairSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    first_photo = GalleryPhotoSerializer(source="from_photo", read_only=True)
    second_photo = GalleryPhotoSerializer(source="to_photo", read_only=True)
    similarity_type = SimilarityTypeField(read_only=True)


class NextSimilarPhotoPairSerializer(serializers.Serializer):
    pair = SimilarPhotoPairSerializer(allow_null=True, read_only=True)


class NextPairQuerySerializer(serializers.Serializer):
    photo = serializers.PrimaryKeyRelatedField(
        queryset=Photo.objects.all(), required=False, default=None, help_text="Prefer pairs of this photo."
    )


class PhotoSimilarityReviewSerializer(serializers.Serializer):
    photo_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        min_length=2,
        max_length=MAX_PHOTOS_PER_REVIEW,
        help_text="Every pair of these photos gets the similarity type.",
    )
    similarity_type = serializers.ChoiceField(choices=list(SIMILARITY_TYPES.values()))

    def validate_photo_ids(self, photo_ids: list[int]) -> list[Photo]:
        unique_ids = list(dict.fromkeys(photo_ids))
        if len(unique_ids) < 2:
            raise serializers.ValidationError(_("Give at least two different photos."))
        photos = Photo.objects.in_bulk(unique_ids)
        unknown = set(unique_ids) - set(photos)
        if unknown:
            raise serializers.ValidationError(
                _("Unknown photo ids: %(ids)s") % {"ids": ", ".join(str(photo_id) for photo_id in sorted(unknown))}
            )
        return [photos[photo_id] for photo_id in unique_ids]

    def to_similarity_type(self) -> int:
        name = self.validated_data["similarity_type"]
        return next(value for value, each in SIMILARITY_TYPES.items() if each == name)


class PhotoSimilarityReviewResultSerializer(serializers.Serializer):
    points = serializers.IntegerField(read_only=True)
