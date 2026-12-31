import json
from typing import Any

import pytest
from django.contrib.auth.models import User
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import Album, Photo
from ajapaik.ajapaik_face_recognition.models import (
    FaceRecognitionRectangle,
    FaceRecognitionRectangleSubjectDataSuggestion,
)

SUBJECT_DATA_URL = "/face-recognition/api/v1/subject-data/"
CSRF_TOKEN = "a" * 32


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


@pytest.fixture
def rectangle() -> FaceRecognitionRectangle:
    photo = Photo(description="Portrait")
    photo.light_save()
    return FaceRecognitionRectangle.objects.create(photo=photo, coordinates=json.dumps([1, 2, 3, 4]))


def _subject_data(rectangle: FaceRecognitionRectangle, **extra: Any) -> dict[str, Any]:
    return {"annotationId": rectangle.id, "ageGroup": "ADULT", "gender": "MALE", **extra}


@pytest.mark.django_db
def test_subject_data_rejects_anonymous_requests_even_with_a_profile_id(rectangle: FaceRecognitionRectangle) -> None:
    victim = _make_user("subject_data_victim")
    person = Album.objects.create(name="Someone else", atype=Album.PERSON)

    response = APIClient().post(
        SUBJECT_DATA_URL, _subject_data(rectangle, profile=victim.id, newSubjectId=person.id)
    )

    assert response.status_code == 403
    rectangle.refresh_from_db()
    assert rectangle.subject_consensus_id is None
    assert not FaceRecognitionRectangleSubjectDataSuggestion.objects.exists()


@pytest.mark.django_db
def test_subject_data_requires_csrf_token(rectangle: FaceRecognitionRectangle) -> None:
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(_make_user("subject_data_no_csrf"))

    assert client.post(SUBJECT_DATA_URL, _subject_data(rectangle)).status_code == 403
    assert not FaceRecognitionRectangleSubjectDataSuggestion.objects.exists()


@pytest.mark.django_db
def test_subject_data_is_saved_for_the_logged_in_user_not_a_posted_profile(
    rectangle: FaceRecognitionRectangle,
) -> None:
    user = _make_user("subject_data_user")
    other = _make_user("subject_data_other")
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(user)
    client.cookies["csrftoken"] = CSRF_TOKEN

    response = client.post(
        SUBJECT_DATA_URL, _subject_data(rectangle, profile=other.id), HTTP_X_CSRFTOKEN=CSRF_TOKEN
    )

    assert response.status_code == 200
    suggestion = FaceRecognitionRectangleSubjectDataSuggestion.objects.get(face_recognition_rectangle=rectangle)
    assert (suggestion.proposer_id, suggestion.age, suggestion.gender) == (user.id, 1, 1)
