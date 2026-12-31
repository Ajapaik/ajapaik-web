from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import ImageSimilarity, Photo, Points

REVIEW_URL = "/api/v2/photo-similarities/"
NEXT_PAIR_URL = "/api/v2/similar-photo-pairs/next/"


@pytest.fixture(autouse=True)
def _no_search_index(db: Any) -> Any:
    with patch("ajapaik.ajapaik.models.connections"):
        yield


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo() -> Photo:
    photo = Photo(description="Street", width=400, height=300)
    photo.light_save()
    return photo


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_authenticate(user)
    return client


def _pair(first: Photo, second: Photo, **fields: Any) -> ImageSimilarity:
    ImageSimilarity.objects.create(from_photo=second, to_photo=first, **fields)
    return ImageSimilarity.objects.create(from_photo=first, to_photo=second, **fields)


def test_similar_photos_leave_out_photos_marked_different() -> None:
    photo, similar, found, different = (_make_photo() for _ in range(4))
    _pair(photo, similar, similarity_type=ImageSimilarity.SIMILAR, confirmed=True)
    _pair(photo, found)
    _pair(photo, different, similarity_type=ImageSimilarity.DIFFERENT, confirmed=True)

    response = APIClient().get(f"/api/v2/photos/{photo.id}/similar-photos/")

    assert response.status_code == 200
    assert [
        (each["photo"]["id"], each["similarity_type"], each["confirmed"]) for each in response.json()["results"]
    ] == [(similar.id, "similar", True), (found.id, None, False)]
    assert APIClient().get("/api/v2/photos/999999/similar-photos/").status_code == 404


def test_reviewing_photo_similarity_gives_points_once_per_pair() -> None:
    user = _make_user("similarity_reviewer")
    first, second = _make_photo(), _make_photo()
    client = _client_for(user)

    response = client.post(REVIEW_URL, {"photo_ids": [first.id, second.id], "similarity_type": "duplicate"}, format="json")

    assert (response.status_code, response.json()) == (201, {"points": 20})
    assert set(ImageSimilarity.objects.values_list("from_photo_id", "similarity_type", "confirmed")) == {
        (first.id, ImageSimilarity.DUPLICATE, True),
        (second.id, ImageSimilarity.DUPLICATE, True),
    }
    again = client.post(REVIEW_URL, {"photo_ids": [first.id, second.id], "similarity_type": "duplicate"}, format="json")
    assert again.json() == {"points": 0}
    assert Points.objects.filter(user=user.profile, action=Points.CONFIRM_IMAGE_SIMILARITY).count() == 2


def test_reviewing_photo_similarity_validates_photos() -> None:
    client = _client_for(_make_user("careless_reviewer"))
    photo = _make_photo()

    def review(photo_ids: list[int], similarity_type: str = "similar") -> Any:
        return client.post(REVIEW_URL, {"photo_ids": photo_ids, "similarity_type": similarity_type}, format="json")

    assert list(review([photo.id, photo.id]).json()) == ["photo_ids"]
    assert list(review([photo.id, 999999]).json()) == ["photo_ids"]
    assert list(review([photo.id, _make_photo().id], "same").json()) == ["similarity_type"]
    assert APIClient().post(REVIEW_URL, {}, format="json").status_code == 401


def test_next_pair_skips_pairs_the_user_has_reviewed() -> None:
    user = _make_user("pair_reviewer")
    photo, other, third = _make_photo(), _make_photo(), _make_photo()
    first_pair = _pair(photo, other)
    third_pair = _pair(third, other)
    client = _client_for(user)

    assert client.get(NEXT_PAIR_URL).json()["pair"]["id"] == first_pair.id - 1
    preferred = client.get(NEXT_PAIR_URL, {"photo": third.id}).json()["pair"]
    assert (preferred["id"], preferred["first_photo"]["id"], preferred["second_photo"]["id"]) == (
        third_pair.id, third.id, other.id
    )
    client.post(REVIEW_URL, {"photo_ids": [photo.id, other.id, third.id], "similarity_type": "different"}, format="json")
    assert client.get(NEXT_PAIR_URL).json() == {"pair": None}
    assert APIClient().get(NEXT_PAIR_URL).status_code == 401
