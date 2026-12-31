import json
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone
from django.utils.crypto import get_random_string
from django.utils.http import urlencode

from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo, Points
from ajapaik.ajapaik_face_recognition.models import (
    FaceRecognitionRectangle,
    FaceRecognitionRectangleFeedback,
    FaceRecognitionRectangleSubjectDataSuggestion,
    FaceRecognitionUserSuggestion,
)
from ajapaik.ajapaik_object_recognition.models import (
    ObjectAnnotationClass,
    ObjectDetectionAnnotation,
    ObjectDetectionModel,
)
from ajapaik.ajapaik_object_recognition.service.object_annotation.detection_models import (
    OBJECT_DETECTION_MODEL_NAME,
)

TRANSLATIONS = json.dumps({"en": "Horse", "et": "Hobune", "ru": "Лошадь"})


@pytest.fixture(autouse=True)
def _no_external_services() -> Any:
    with (
        patch("ajapaik.ajapaik.models.connections"),
        patch(
            "ajapaik.ajapaik_curator.curator_drivers.wikidata.get_label_translation",
            return_value=TRANSLATIONS,
        ),
    ):
        yield


@pytest.fixture
def detection_model() -> ObjectDetectionModel:
    return ObjectDetectionModel.objects.create(model_file_name=OBJECT_DETECTION_MODEL_NAME)


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo() -> Photo:
    photo = Photo(description="Street")
    photo.light_save()
    return photo


def _client_for(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _post_form(client: Client, url: str, data: dict[str, Any]) -> Any:
    return client.post(url, urlencode(data), content_type="application/x-www-form-urlencoded")


def _add_annotation_payload(photo: Photo, **extra: Any) -> dict[str, Any]:
    return {
        "isSavingObject": "false",
        "wikiDataLabelId": "",
        "subjectId": "",
        "photoId": photo.id,
        "gender": "UNSURE",
        "ageGroup": "UNSURE",
        "x1": "10.6",
        "x2": "50",
        "y1": "20",
        "y2": "80.2",
        **extra,
    }


def _make_object_annotation(photo: Photo, user: User, detection_model: ObjectDetectionModel) -> ObjectDetectionAnnotation:
    label = ObjectAnnotationClass.objects.create(
        wikidata_id="Q726", translations=TRANSLATIONS, detection_model=detection_model
    )
    annotation = ObjectDetectionAnnotation.objects.create(
        photo=photo, x1=1, y1=2, x2=3, y2=4, detected_object=label, user=user.profile, is_manual_detection=True
    )
    photo.annotation_count = 1
    photo.light_save()
    return annotation


@pytest.mark.django_db
def test_legacy_add_annotation_saves_object(detection_model: ObjectDetectionModel) -> None:
    user = _make_user("legacy_object_adder")
    photo = _make_photo()

    response = _post_form(
        _client_for(user),
        "/object-recognition/add-annotation/",
        _add_annotation_payload(photo, isSavingObject="true", wikiDataLabelId="Q726"),
    )

    assert response.status_code == 200
    assert json.loads(response.content) == {"isOk": True, "data": None}
    annotation = ObjectDetectionAnnotation.objects.get(photo=photo)
    assert (annotation.x1, annotation.y1, annotation.x2, annotation.y2) == (10.6, 20, 50, 80.2)
    assert (annotation.detected_object.wikidata_id, annotation.detected_object.translations) == ("Q726", TRANSLATIONS)
    assert annotation.user_id == user.id
    assert annotation.is_manual_detection
    photo.refresh_from_db()
    assert photo.annotation_count == 1
    assert photo.first_annotation == photo.latest_annotation == annotation.created_on


@pytest.mark.django_db
def test_legacy_add_annotation_saves_face_with_subject_and_age() -> None:
    user = _make_user("legacy_face_adder")
    photo = _make_photo()
    person = Album.objects.create(name="Jaan Tamm", atype=Album.PERSON)

    response = _post_form(
        _client_for(user),
        "/object-recognition/add-annotation/",
        _add_annotation_payload(photo, subjectId=person.id, ageGroup="ADULT"),
    )

    assert response.status_code == 200
    rectangle = FaceRecognitionRectangle.objects.get(photo=photo)
    assert rectangle.decode_coordinates() == [20, 50, 80, 10]
    assert (rectangle.user_id, rectangle.origin) == (user.id, FaceRecognitionRectangle.USER)
    assert (rectangle.subject_consensus_id, rectangle.age, rectangle.gender) == (person.id, 1, 2)
    subject_data = FaceRecognitionRectangleSubjectDataSuggestion.objects.get(face_recognition_rectangle=rectangle)
    assert (subject_data.proposer_id, subject_data.age, subject_data.gender) == (user.id, 1, 2)
    suggestion = FaceRecognitionUserSuggestion.objects.get(rectangle=rectangle)
    assert (suggestion.user_id, suggestion.subject_album_id) == (user.id, person.id)
    assert AlbumPhoto.objects.filter(album=person, photo=photo, type=AlbumPhoto.FACE_TAGGED).count() == 1
    assert sorted(Points.objects.filter(user=user.profile).values_list("action", "points")) == sorted(
        [(Points.SUGGESTION_SUBJECT_AGE, 20), (Points.CONFIRM_SUBJECT, 75)]
    )
    photo.refresh_from_db()
    assert photo.annotation_count == 1


@pytest.mark.django_db
def test_legacy_add_annotation_skips_unknown_face_data() -> None:
    user = _make_user("legacy_face_unknown")
    photo = _make_photo()

    response = _post_form(_client_for(user), "/object-recognition/add-annotation/", _add_annotation_payload(photo))

    assert response.status_code == 200
    rectangle = FaceRecognitionRectangle.objects.get(photo=photo)
    assert rectangle.subject_consensus_id is None
    assert not FaceRecognitionRectangleSubjectDataSuggestion.objects.exists()
    assert not FaceRecognitionUserSuggestion.objects.exists()
    assert not Points.objects.exists()


@pytest.mark.django_db
def test_legacy_update_object_annotation_changes_own_recent_label_only(detection_model: ObjectDetectionModel) -> None:
    author = _make_user("legacy_object_author")
    other = _make_user("legacy_object_other")
    photo = _make_photo()
    annotation = _make_object_annotation(photo, author, detection_model)
    payload = "rectangleId={}&wikiDataLabelId=Q144".format(annotation.id)

    assert _client_for(other).put(
        "/object-recognition/update-annotation/", payload, content_type="application/x-www-form-urlencoded"
    ).status_code == 200
    annotation.refresh_from_db()
    assert annotation.detected_object.wikidata_id == "Q726"

    response = _client_for(author).put(
        "/object-recognition/update-annotation/", payload, content_type="application/x-www-form-urlencoded"
    )

    assert response.status_code == 200
    annotation.refresh_from_db()
    assert annotation.detected_object.wikidata_id == "Q144"
    photo.refresh_from_db()
    assert photo.latest_annotation == annotation.modified_on

    ObjectDetectionAnnotation.objects.filter(pk=annotation.pk).update(created_on=timezone.now() - timedelta(hours=25))
    _client_for(author).put(
        "/object-recognition/update-annotation/",
        "rectangleId={}&wikiDataLabelId=Q726".format(annotation.id),
        content_type="application/x-www-form-urlencoded",
    )
    annotation.refresh_from_db()
    assert annotation.detected_object.wikidata_id == "Q144"


@pytest.mark.django_db
def test_legacy_remove_object_annotation_is_allowed_for_any_registered_user(
    detection_model: ObjectDetectionModel,
) -> None:
    photo = _make_photo()
    annotation = _make_object_annotation(photo, _make_user("legacy_object_owner"), detection_model)

    response = _client_for(_make_user("legacy_object_remover")).delete(
        f"/object-recognition/remove-annotation/{annotation.id}/"
    )

    assert response.status_code == 200
    assert json.loads(response.content) == {"isOk": True, "data": None}
    annotation.refresh_from_db()
    assert annotation.deleted_on is not None
    photo.refresh_from_db()
    assert (photo.annotation_count, photo.first_annotation, photo.latest_annotation) == (0, None, None)


@pytest.mark.django_db
def test_legacy_remove_face_annotation_unlinks_person_after_last_face() -> None:
    photo = _make_photo()
    person = Album.objects.create(name="Mari Maasikas", atype=Album.PERSON)
    first, second = (
        FaceRecognitionRectangle.objects.create(photo=photo, coordinates="[1, 2, 3, 4]", subject_consensus=person)
        for _ in range(2)
    )
    AlbumPhoto.objects.create(album=person, photo=photo, type=AlbumPhoto.FACE_TAGGED)
    photo.annotation_count = 2
    photo.light_save()
    client = _client_for(_make_user("legacy_face_remover"))

    assert client.delete(f"/face-recognition/remove-annotation/{first.id}/").status_code == 200
    assert AlbumPhoto.objects.filter(album=person, photo=photo).exists()

    response = client.delete(f"/face-recognition/remove-annotation/{second.id}/")

    assert json.loads(response.content) == {"isOk": True, "data": None}
    assert not FaceRecognitionRectangle.objects.filter(deleted__isnull=True).exists()
    assert not AlbumPhoto.objects.filter(album=person, photo=photo).exists()
    photo.refresh_from_db()
    assert (photo.annotation_count, photo.first_annotation, photo.latest_annotation) == (0, None, None)


@pytest.mark.django_db
def test_legacy_face_feedback_stores_feedback_and_age_correction() -> None:
    user = _make_user("legacy_face_reviewer")
    photo = _make_photo()
    person = Album.objects.create(name="Someone", atype=Album.PERSON)
    rectangle = FaceRecognitionRectangle.objects.create(photo=photo, coordinates="[1, 2, 3, 4]")
    payload = (
        "isFaceAnnotation=true&isCorrectName=false&alternativeSubjectId={}&isCorrectAge=false"
        "&alternativeAgeGroup=CHILD&isCorrectGender=true&alternativeGender="
    ).format(person.id)

    response = _client_for(user).post(
        f"/face-recognition/annotation/{rectangle.id}/feedback/",
        payload,
        content_type="application/x-www-form-urlencoded",
    )

    assert json.loads(response.content) == {"isOk": True}
    feedback = FaceRecognitionRectangleFeedback.objects.get(rectangle=rectangle)
    assert (feedback.user_id, feedback.is_correct, feedback.is_correct_person, feedback.alternative_subject_id) == (
        user.id,
        True,
        False,
        person.id,
    )
    subject_data = FaceRecognitionRectangleSubjectDataSuggestion.objects.get(face_recognition_rectangle=rectangle)
    assert (subject_data.age, subject_data.gender) == (0, None)
    photo.refresh_from_db()
    assert photo.latest_annotation is not None
