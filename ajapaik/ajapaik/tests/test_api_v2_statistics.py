import pytest
from django.core.cache import cache
from rest_framework.test import APIClient


@pytest.mark.django_db
def test_statistics_are_public_and_share_legacy_cache() -> None:
    stats = {
        "photos_count": 417,
        "contributing_users_count": 3,
        "photos_geotagged_count": 18,
        "rephotos_count": 60,
        "rephotographing_users_count": 2,
        "photos_with_rephotos_count": 46,
        "person_annotation_count": 5,
        "person_annotation_count_with_person_album": 0,
        "person_annotation_count_with_subject_data": 5,
    }
    cache.set("general_info_modal_cache", stats, 60)
    try:
        response = APIClient().get("/api/v2/statistics/")
        assert response.status_code == 200
        assert response.json() == stats
    finally:
        cache.delete("general_info_modal_cache")


@pytest.mark.django_db
def test_statistics_are_calculated_when_cache_is_empty() -> None:
    cache.delete("general_info_modal_cache")
    try:
        response = APIClient().get("/api/v2/statistics/")
        assert response.status_code == 200
        assert response.json()["photos_count"] == 0
        assert cache.get("general_info_modal_cache") == response.json()
    finally:
        cache.delete("general_info_modal_cache")
