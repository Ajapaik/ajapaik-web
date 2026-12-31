from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.test import Client, override_settings
from django.utils import timezone
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import (
    Dating,
    GeoTag,
    Photo,
    PhotoLike,
    Points,
    ProfileMergeToken,
    Transcription,
)

SIMPLE_STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
LEGACY_COUNTS = (
    "actions",
    "commented_pictures",
    "curated_pictures",
    "datings",
    "face_annotations",
    "face_annotations_pictures",
    "geotag_confirmations",
    "geotagged_pictures",
    "object_annotations",
    "object_annotations_pictures",
    "photo_likes",
    "photo_suggestions",
    "rephotographed_pictures",
    "rephotos",
    "similar_pictures",
    "transcriptions",
    "user_points",
)


@pytest.fixture(autouse=True)
def _profile_environment(db: Any) -> Any:
    with override_settings(STORAGES=SIMPLE_STORAGES), patch("ajapaik.ajapaik.models.connections"):
        yield


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo(**fields: Any) -> Photo:
    photo = Photo(description="Street", **fields)
    photo.light_save()
    return photo


def _make_contributor() -> User:
    """A user with one or two contributions of most kinds."""
    user = _make_user("contributor")
    profile = user.profile
    original = _make_photo()
    other = _make_photo()
    _make_photo(user=profile)
    _make_photo(user=profile, rephoto_of=original)
    _make_photo(user=profile, rephoto_of=original)
    for photo, geotag_type in ((original, GeoTag.MAP), (original, GeoTag.MAP), (other, GeoTag.CONFIRMATION)):
        GeoTag.objects.create(user=profile, photo=photo, lat=58.38, lon=26.72, type=geotag_type, trustworthiness=0.5)
    PhotoLike.objects.create(profile=profile, photo=original, level=1)
    Dating.objects.create(profile=profile, photo=original, raw="1920")
    Transcription.objects.create(user=profile, photo=original, text="Hello")
    Points.objects.create(user=profile, action=Points.GEOTAG, points=30, created=timezone.now())
    Points.objects.create(user=profile, action=Points.GEOTAG, points=12, created=timezone.now())
    return user


def test_legacy_profile_page_counts_contributions() -> None:
    user = _make_contributor()

    response = Client().get(f"/user/{user.profile.id}/")

    assert response.status_code == 200
    assert {key: response.context[key] for key in LEGACY_COUNTS} == {
        # Rephotos are counted twice in the actions.
        "actions": 10,
        "commented_pictures": 0,
        "curated_pictures": 1,
        "datings": 1,
        "face_annotations": 0,
        "face_annotations_pictures": 0,
        "geotag_confirmations": 1,
        "geotagged_pictures": 1,
        "object_annotations": 0,
        "object_annotations_pictures": 0,
        "photo_likes": 1,
        "photo_suggestions": 0,
        "rephotographed_pictures": 1,
        "rephotos": 2,
        "similar_pictures": 0,
        "transcriptions": 1,
        "user_points": 42,
    }
    assert response.context["is_current_user"] is False


def test_legacy_profile_page_redirects_merged_profiles() -> None:
    source, target = _make_user("merged_away"), _make_user("merged_into")
    ProfileMergeToken.objects.create(
        source_profile=source.profile, target_profile=target.profile, profile=target.profile, used=timezone.now()
    )

    response = Client().get(f"/user/{source.profile.id}/")

    assert (response.status_code, response["Location"]) == (302, f"/user/{target.profile.id}/")


def test_v2_user_profile_shows_points_and_contributions() -> None:
    user = _make_contributor()
    user.profile.google_plus_picture = "https://example.com/me.jpg"
    user.profile.save()

    response = APIClient().get(f"/api/v2/users/{user.profile.id}/")

    assert response.status_code == 200
    assert response.json() == {
        "user": {"id": user.id, "display_name": user.profile.get_display_name, "profile_url": f"/user/{user.id}/"},
        "picture_url": "https://example.com/me.jpg",
        "points": 42,
        "contributions": {
            "action_count": 10,
            "commented_photos": 0,
            "uploaded_photos": 1,
            "dated_photos": 1,
            "face_annotations": 0,
            "face_annotated_photos": 0,
            "geotagged_photos": 1,
            "confirmed_photo_locations": 1,
            "object_annotations": 0,
            "object_annotated_photos": 0,
            "liked_photos": 1,
            "categorized_photos": 0,
            "rephotos": 2,
            "rephotographed_photos": 1,
            "similar_photo_suggestions": 0,
            "transcribed_photos": 1,
        },
    }


def test_v2_user_profile_of_a_merged_or_missing_user() -> None:
    source, target = _make_user("v2_merged_away"), _make_user("v2_merged_into")
    ProfileMergeToken.objects.create(
        source_profile=source.profile, target_profile=target.profile, profile=target.profile, used=timezone.now()
    )
    client = APIClient()

    assert client.get(f"/api/v2/users/{source.profile.id}/").json()["user"]["id"] == target.id
    assert client.get("/api/v2/users/999999/").status_code == 404

