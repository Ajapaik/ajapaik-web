import os
from typing import Any
from unittest.mock import patch

import pytest
from PIL import Image
from django.contrib.auth.models import User
from django.utils.crypto import get_random_string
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
    # Photo id -> (mirrored, counter-clockwise degrees) of the file on disk, mirrored first and then rotated.
    files: dict[int, tuple[bool, int]] = {}

    def file_of(photo: Photo) -> tuple[bool, int]:
        return files.get(photo.id, (bool(photo.flip), photo.rotated or 0))

    def flip(photo: Photo) -> None:
        mirrored, degrees = file_of(photo)
        files[photo.id] = (not mirrored, (360 - degrees) % 360)
        photo.flip = not photo.flip
        photo.light_save()

    def invert(photo: Photo) -> None:
        photo.invert = not photo.invert
        photo.light_save()

    def rotate(photo: Photo, degrees: int) -> None:
        mirrored, file_degrees = file_of(photo)
        files[photo.id] = (mirrored, (file_degrees + degrees - (photo.rotated or 0)) % 360)
        photo.rotated = degrees % 360
        photo.light_save()

    with (
        patch.object(Photo, "do_flip", autospec=True, side_effect=flip) as do_flip,
        patch.object(Photo, "do_invert", autospec=True, side_effect=invert) as do_invert,
        patch.object(Photo, "do_rotate", autospec=True, side_effect=rotate) as do_rotate,
    ):
        yield {"flip": do_flip, "invert": do_invert, "rotate": do_rotate, "files": files}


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

    client.post(url, {"photoIds": [photo.id], "flip": "undefined", "invert": True, "rotated": "undefined"},
                format="json")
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
def test_rotating_twice_stores_the_absolute_angle(settings: Any) -> None:
    settings.IIIF_THUMBNAILS_ENABLED = True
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


@pytest.mark.django_db
def test_category_suggestions_follow_the_majority() -> None:
    photo = _make_photo()
    url = f"/api/v2/photos/{photo.id}/categories/"
    for username in ("scene_a", "scene_b"):
        _client_for(_make_user(username)).put(url, {"scene": "exterior"}, format="json")
    client = _client_for(_make_user("scene_c"))

    response = client.put(url, {"scene": "interior", "viewpoint_elevation": "raised"}, format="json")

    assert response.status_code == 200
    assert response.json() == {
        "scene": {"consensus": "exterior", "mine": "interior"},
        "viewpoint_elevation": {"consensus": "raised", "mine": "raised"},
        "results": {
            "scene": {"status": "saved", "consensus_follows_suggestion": False, "points": 20},
            "viewpoint_elevation": {"status": "saved", "consensus_follows_suggestion": True, "points": 20},
        },
    }
    response = client.put(url, {"scene": "interior"}, format="json")
    assert response.json()["results"] == {
        "scene": {"status": "already_suggested", "consensus_follows_suggestion": True, "points": 0},
        "viewpoint_elevation": None,
    }
    assert client.get(url).json() == {
        "scene": {"consensus": "exterior", "mine": "interior"},
        "viewpoint_elevation": {"consensus": "raised", "mine": "raised"},
    }
    assert PhotoSceneSuggestion.objects.count() == 3


@pytest.mark.django_db
@pytest.mark.parametrize("payload", [{}, {"scene": "outdoors"}, {"viewpoint_elevation": None}])
def test_category_suggestions_reject_invalid_input(payload: dict[str, Any]) -> None:
    photo = _make_photo()

    response = _client_for(_make_user("scene_invalid")).put(
        f"/api/v2/photos/{photo.id}/categories/", payload, format="json"
    )

    assert response.status_code == 400
    assert not PhotoSceneSuggestion.objects.exists()


@pytest.mark.django_db
def test_photo_suggestions_require_a_registered_user_and_an_existing_photo() -> None:
    photo = _make_photo()
    client = _client_for(_make_user("suggestion_404"))

    for path in ("categories", "transformations"):
        assert APIClient().get(f"/api/v2/photos/{photo.id}/{path}/").status_code == 401
        assert client.get(f"/api/v2/photos/999999/{path}/").status_code == 404


@pytest.mark.django_db
def test_transformation_suggestions_change_the_image_and_report_results(image_operations: dict[str, Any]) -> None:
    user = _make_user("transformer")
    photo = _make_photo(width=40, height=30)
    url = f"/api/v2/photos/{photo.id}/transformations/"
    client = _client_for(user)

    response = client.put(url, {"flip": True, "rotation": 90}, format="json")

    assert response.status_code == 200
    data = response.json()
    assert (data["flip"], data["invert"], data["rotation"]) == (
        {"consensus": True, "mine": True},
        {"consensus": None, "mine": None},
        {"consensus": 90, "mine": 90},
    )
    assert data["results"] == {
        "flip": {"status": "saved", "consensus_follows_suggestion": True, "points": 40},
        "invert": None,
        "rotation": {"status": "saved", "consensus_follows_suggestion": True, "points": 20},
    }
    assert set(data["media"]) >= {"iiif_service_url", "version", "width", "height"}
    assert image_operations["rotate"].call_args.args[1] == 270
    assert image_operations["flip"].call_count == 1
    assert image_operations["files"][photo.id] == (True, 270)

    response = client.put(url, {"flip": False}, format="json")

    assert response.json()["results"]["flip"] == {"status": "changed", "consensus_follows_suggestion": True, "points": 0}
    assert image_operations["flip"].call_count == 2
    assert client.get(url).json()["flip"] == {"consensus": False, "mine": False}


@pytest.mark.django_db
@pytest.mark.parametrize("stored_rotation", [90, 270])
def test_flipping_a_quarter_turned_photo_keeps_its_iiif_rotation(
    image_operations: dict[str, Any], stored_rotation: int
) -> None:
    photo = _make_photo(rotated=stored_rotation)
    url = f"/api/v2/photos/{photo.id}/transformations/"
    client = _client_for(_make_user("flipper"))
    iiif_rotation = client.get(url).json()["rotation"]["consensus"]
    assert iiif_rotation == 360 - stored_rotation

    data = client.put(url, {"flip": True}, format="json").json()

    assert (data["flip"]["consensus"], data["rotation"]["consensus"]) == (True, iiif_rotation)
    assert image_operations["files"][photo.id] == (True, stored_rotation)

    data = client.put(url, {"flip": False}, format="json").json()

    assert (data["flip"]["consensus"], data["rotation"]["consensus"]) == (False, iiif_rotation)
    assert image_operations["files"][photo.id] == (False, stored_rotation)


@pytest.mark.django_db
def test_rotating_a_flipped_photo_uses_iiif_rotation(image_operations: dict[str, Any]) -> None:
    photo = _make_photo(flip=True)
    url = f"/api/v2/photos/{photo.id}/transformations/"

    data = _client_for(_make_user("rotator")).put(url, {"rotation": 90}, format="json").json()

    assert (data["flip"]["consensus"], data["rotation"]) == (True, {"consensus": 90, "mine": 90})
    assert image_operations["files"][photo.id] == (True, 270)
    assert PhotoRotationSuggestion.objects.get().rotated == 270


@pytest.mark.django_db
@pytest.mark.parametrize("payload", [{}, {"rotation": 45}, {"flip": "maybe"}])
def test_transformation_suggestions_reject_invalid_input(payload: dict[str, Any]) -> None:
    photo = _make_photo()

    response = _client_for(_make_user("transform_invalid")).put(
        f"/api/v2/photos/{photo.id}/transformations/", payload, format="json"
    )

    assert response.status_code == 400
