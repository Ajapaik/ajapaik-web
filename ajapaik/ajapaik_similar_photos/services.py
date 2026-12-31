from collections.abc import Sequence
from itertools import combinations

from django.db.models import QuerySet

from ajapaik.ajapaik.models import ImageSimilarity, ImageSimilaritySuggestion, Photo, Profile


def get_similar_photos(photo: Photo) -> QuerySet[ImageSimilarity]:
    """Photos similar to or duplicates of ``photo``, as on the photo page.

    Pairs found automatically have no similarity type until someone reviews them; pairs marked different are left out.
    """
    return (
        ImageSimilarity.objects.filter(from_photo=photo)
        .exclude(similarity_type=ImageSimilarity.DIFFERENT)
        .select_related("to_photo")
        .order_by("id")
    )


def get_next_similarity_to_review(profile: Profile, photo: Photo | None = None) -> ImageSimilarity | None:
    """An unconfirmed pair the profile has not reviewed, preferably one of ``photo``."""
    reviewed_ids = ImageSimilaritySuggestion.objects.filter(proposer=profile).values("image_similarity_id")
    candidates = (
        ImageSimilarity.objects.filter(confirmed=False)
        .exclude(id__in=reviewed_ids)
        .select_related("from_photo", "to_photo")
        .order_by("id")
    )
    if photo is not None:
        similarity = candidates.filter(from_photo=photo).first()
        if similarity is not None:
            return similarity
    return candidates.first()


def review_photo_similarity(profile: Profile, photos: Sequence[Photo], similarity_type: int) -> int:
    """Mark every pair of ``photos`` as different, similar or duplicates; returns the points earned."""
    return sum(
        ImageSimilarity.add_or_update(first, second, True, similarity_type, profile)
        for first, second in combinations(photos, 2)
    )
