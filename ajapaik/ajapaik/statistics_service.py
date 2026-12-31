from dataclasses import asdict, dataclass

from django.conf import settings
from django.core.cache import cache
from django.db.models import Q

from ajapaik.ajapaik.models import GeoTag, Photo
from ajapaik.ajapaik_face_recognition.models import FaceRecognitionRectangle


@dataclass(frozen=True)
class GeneralStatistics:
    photos_count: int
    contributing_users_count: int
    photos_geotagged_count: int
    rephotos_count: int
    rephotographing_users_count: int
    photos_with_rephotos_count: int
    person_annotation_count: int
    person_annotation_count_with_person_album: int
    person_annotation_count_with_subject_data: int


def get_general_statistics() -> GeneralStatistics:
    cached_data = cache.get("general_info_modal_cache")
    if cached_data is None:
        photos = Photo.objects.filter(rephoto_of__isnull=True)
        rephotos = Photo.objects.filter(rephoto_of__isnull=False)
        annotations = FaceRecognitionRectangle.objects.filter(deleted=None)
        stats = GeneralStatistics(
            photos_count=photos.count(),
            contributing_users_count=GeoTag.objects.distinct("user").count(),
            photos_geotagged_count=photos.filter(lat__isnull=False, lon__isnull=False).count(),
            rephotos_count=rephotos.count(),
            rephotographing_users_count=rephotos.order_by("user").distinct("user").count(),
            photos_with_rephotos_count=rephotos.order_by("rephoto_of_id").distinct("rephoto_of_id").count(),
            person_annotation_count=annotations.count(),
            person_annotation_count_with_person_album=annotations.exclude(subject_consensus=None).count(),
            person_annotation_count_with_subject_data=annotations.exclude(Q(gender=None) & Q(age=None)).count(),
        )
        cache.set("general_info_modal_cache", asdict(stats), settings.GENERAL_INFO_MODAL_CACHE_TTL)
        return stats
    return GeneralStatistics(**cached_data)
