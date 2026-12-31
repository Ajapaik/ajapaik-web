import os
from typing import Any
from unittest.mock import patch

import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.utils.crypto import get_random_string
from PIL import Image
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import (
    Photo,
    PhotoFlipSuggestion,
    PhotoRotationSuggestion,
    PhotoSceneSuggestion,
    PhotoViewpointElevationSuggestion,
    Points,
)


@pytest.fixture(autouse=True)
def _no_search_index() -> Any:
    with patch("ajapaik.ajapaik.models.connections"):
        yield


@pytest.fixture
def image_operations() -> Any:
    def flip(photo: Photo) -> None:
        photo.flip = not photo.flip
        photo.light_save()

    def invert(photo: Photo) -> None:
        photo.invert = not photo.invert
        photo.light_save()

    def rotate(photo: Photo, degrees: int) -> None:
        photo.rotated = degrees
        photo.light_save()

    with (
        patch.object(Photo, "do_flip", autospec=True, side_effect=flip) as do_flip,
        patch.object(Photo, "do_invert", autospec=True, side_effect=invert) as do_invert,
        patch.object(Photo, "do_rotate", autospec=True, side_effect=rotate) as do_rotate,
    ):
        yield {"flip": do_flip, "invert": do_invert, "rotate": do_rotate}


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo(**fields: Any) -> Photo:
    photo = Photo(description="Town hall", **fields)
    photo.light_save()
    return photo


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_login(user)
    return client


@pytest.mark.django_db
def test_legacy_category_suggestion_sets_consensus_and_awards_points() -> None:
    user = _make_user("legacy_categorizer")
    photo = _make_photo()

    response = _client_for(user).post(
        "/api/v1/photo/suggestion/",
        {"photoIds": [photo.id], "scene": "Interior", "viewpointElevation": "Aerial"},
        format="json",
    )

    assert response.json() == {"message": "Your suggestion has been saved"}
    photo.refresh_from_db()
    assert (photo.scene, photo.viewpoint_elevation) == (Photo.INTERIOR, Photo.AERIAL)
    assert sorted(Points.objects.filter(user=user.profile).values_list("action", "points")) == sorted(
        [(Points.CATEGORIZE_SCENE, 20), (Points.ADD_VIEWPOINT_ELEVATION, 20)]
    )
    assert PhotoSceneSuggestion.objects.get().proposer_id == user.id
    assert PhotoViewpointElevationSuggestion.objects.get().viewpoint_elevation == Photo.AERIAL

    response = _client_for(user).get(f"/api/v1/photo/suggestion/{photo.id}/")

    assert response.json() == {
        "scene": "Interior",
        "scene_consensus": "Interior",
        "viewpoint_elevation": "Aerial",
        "viewpoint_elevation_consensus": "Aerial",
    }


@pytest.mark.django_db
def test_legacy_category_suggestion_keeps_majority_consensus() -> None:
    photo = _make_photo()
    for username in ("legacy_scene_a", "legacy_scene_b"):
        _client_for(_make_user(username)).post(
            "/api/v1/photo/suggestion/", {"photoIds": [photo.id], "scene": "Exterior", "viewpointElevation": None},
            format="json",
        )

    client = _client_for(_make_user("legacy_scene_c"))
    response = client.post(
        "/api/v1/photo/suggestion/", {"photoIds": [photo.id], "scene": "Interior", "viewpointElevation": None},
        format="json",
    )

    assert response.json() == {"message": "Your suggestion has been saved, but previous consensus remains"}
    photo.refresh_from_db()
    assert photo.scene == Photo.EXTERIOR
    response = client.post(
        "/api/v1/photo/suggestion/", {"photoIds": [photo.id], "scene": "Interior", "viewpointElevation": None},
        format="json",
    )
    assert response.json() == {"message": "You have already submitted this suggestion"}


@pytest.mark.django_db
def test_legacy_applied_operations_flip_rotate_and_report(image_operations: dict[str, Any]) -> None:
    user = _make_user("legacy_editor")
    photo = _make_photo()

    response = _client_for(user).post(
        "/api/v1/photo/applied-operations/",
        {"photoIds": [photo.id], "flip": True, "invert": "undefined", "rotated": 90},
        format="json",
    )

    assert response.json() == {"message": "Your suggestion has been saved", "rotated_by_90": True}
    assert image_operations["flip"].call_count == 1
    assert image_operations["rotate"].call_args.args[1] == 90
    assert not image_operations["invert"].called
    assert sorted(Points.objects.filter(user=user.profile).values_list("action", "points")) == sorted(
        [(Points.FLIP_PHOTO, 40), (Points.ROTATE_PHOTO, 20)]
    )
    assert (PhotoFlipSuggestion.objects.get().flip, PhotoRotationSuggestion.objects.get().rotated) == (True, 90)

    response = _client_for(user).get(f"/api/v1/photo/applied-operations/{photo.id}/")

    assert response.json() == {
        "flip": True,
        "flip_consensus": True,
        "invert": "undefined",
        "invert_consensus": "undefined",
        "rotated": 90,
        "rotated_consensus": 90,
    }


@pytest.mark.django_db
def test_legacy_applied_operations_change_own_suggestion(image_operations: dict[str, Any]) -> None:
    user = _make_user("legacy_editor_change")
    photo = _make_photo()
    client = _client_for(user)
    url = "/api/v1/photo/applied-operations/"

    client.post(url, {"photoIds": [photo.id], "flip": "undefined", "invert": True, "rotated": "undefined"}, format="json")
    response = client.post(
        url, {"photoIds": [photo.id], "flip": "undefined", "invert": False, "rotated": "undefined"}, format="json"
    )

    assert response.json()["message"] == "Your suggestion has been changed"
    assert image_operations["invert"].call_count == 2
    photo.refresh_from_db()
    assert photo.invert is False
    assert Points.objects.filter(user=user.profile).count() == 1


@pytest.mark.django_db
def test_legacy_suggestion_endpoints_require_registered_user() -> None:
    photo = _make_photo()

    assert APIClient().get(f"/api/v1/photo/suggestion/{photo.id}/").status_code == 401
    assert APIClient().get(f"/api/v1/photo/applied-operations/{photo.id}/").status_code == 401


@pytest.mark.django_db
def test_rotating_twice_stores_the_absolute_angle() -> None:
    name = f"uploads/rotate_{get_random_string(8)}.png"
    path = os.path.join(settings.MEDIA_ROOT, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    Image.new("RGB", (32, 16), (255, 255, 255)).save(path)
    photo = _make_photo(width=32, height=16)
    photo.image.name = name
    photo.light_save()

    try:
        photo.do_rotate(90)
        photo.do_rotate(180)
        photo.do_rotate(0)

        photo.refresh_from_db()
        assert photo.rotated == 0
        assert (photo.width, photo.height) == (32, 16)
        with Image.open(path) as image:
            assert image.size == (32, 16)

        photo.do_rotate(270)
        photo.refresh_from_db()
        assert (photo.rotated, photo.width, photo.height) == (270, 16, 32)
    finally:
        os.remove(path)
