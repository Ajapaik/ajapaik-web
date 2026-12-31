import json
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
import requests
from django.contrib.auth.models import User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo, Points
from ajapaik.ajapaik_face_recognition.constants import AgeGroup, Gender
from ajapaik.ajapaik_face_recognition.models import (
    FaceRecognitionRectangle,
    FaceRecognitionRectangleFeedback,
    FaceRecognitionRectangleSubjectDataSuggestion,
    FaceRecognitionUserSuggestion,
)
from ajapaik.ajapaik_face_recognition.services import get_consensus_subject_id
from ajapaik.ajapaik_object_recognition.models import (
    ObjectAnnotationClass,
    ObjectAnnotationFeedback,
    ObjectDetectionAnnotation,
    ObjectDetectionModel,
)
from ajapaik.ajapaik_object_recognition.service.object_annotation.detection_models import (
    OBJECT_DETECTION_MODEL_NAME,
)

TRANSLATIONS = json.dumps({"en": "Horse", "et": "Hobune", "ru": "Лошадь"})
LABEL_LOOKUP = "ajapaik.ajapaik_curator.curator_drivers.wikidata.get_label_translation"


@pytest.fixture(autouse=True)
def _no_external_services() -> Any:
    with patch("ajapaik.ajapaik.models.connections"), patch(LABEL_LOOKUP, return_value=TRANSLATIONS):
        yield


@pytest.fixture
def detection_model() -> ObjectDetectionModel:
    return ObjectDetectionModel.objects.create(model_file_name=OBJECT_DETECTION_MODEL_NAME)


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo() -> Photo:
    photo = Photo(description="Market square")
    photo.light_save()
    return photo


def _make_person(name: str) -> Album:
    return Album.objects.create(name=name, atype=Album.PERSON)


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_login(user)
    return client


def _make_face(photo: Photo, **fields: Any) -> FaceRecognitionRectangle:
    return FaceRecognitionRectangle.objects.create(photo=photo, coordinates="[20, 50, 80, 10]", **fields)


def _make_object(photo: Photo, user: User, detection_model: ObjectDetectionModel) -> ObjectDetectionAnnotation:
    label, _ = ObjectAnnotationClass.objects.get_or_create(
        wikidata_id="Q726", defaults={"translations": TRANSLATIONS, "detection_model": detection_model}
    )
    photo.annotation_count += 1
    photo.light_save()
    return ObjectDetectionAnnotation.objects.create(
        photo=photo, x1=1.5, y1=2, x2=30, y2=40, detected_object=label, user=user.profile, is_manual_detection=True
    )


@pytest.mark.django_db
def test_annotations_are_listed_as_nested_objects_for_anonymous_users(detection_model: ObjectDetectionModel) -> None:
    photo = _make_photo()
    author = _make_user("annotation_author")
    person = _make_person("Jaan Tamm")
    ai_person = _make_person("Mari Maasikas")
    untagged = _make_person("Untagged Person")
    face = _make_face(
        photo, subject_consensus=person, user=author.profile, origin=FaceRecognitionRectangle.USER,
        age=AgeGroup.ADULT, gender=Gender.MALE,
    )
    ai_face = _make_face(photo, subject_ai_suggestion=ai_person)
    _make_face(photo, deleted=timezone.now())
    item = _make_object(photo, author, detection_model)
    for album in (person, untagged):
        AlbumPhoto.objects.create(album=album, photo=photo, type=AlbumPhoto.FACE_TAGGED)

    response = APIClient().get(f"/api/v2/photos/{photo.id}/annotations/")

    assert response.status_code == 200
    data = response.json()
    assert [face["id"] for face in data["faces"]] == [face.id, ai_face.id]
    assert data["faces"][0] == {
        "id": face.id,
        "created_at": data["faces"][0]["created_at"],
        "origin": "user",
        "author": {"id": author.id, "display_name": author.profile.get_display_name, "profile_url": author.profile.get_profile_url},
        "box": {"x1": 10, "y1": 20, "x2": 50, "y2": 80},
        "subject": {"id": person.id, "name": "Jaan Tamm", "source": "consensus"},
        "subject_data": {"age": "adult", "gender": "male"},
        "viewer": None,
    }
    assert data["faces"][1]["subject"] == {"id": ai_person.id, "name": "Mari Maasikas", "source": "ai_suggestion"}
    assert (data["faces"][1]["origin"], data["faces"][1]["author"]) == ("algorithm", None)
    assert data["objects"] == [
        {
            "id": item.id,
            "created_at": data["objects"][0]["created_at"],
            "origin": "user",
            "author": {"id": author.id, "display_name": author.profile.get_display_name, "profile_url": author.profile.get_profile_url},
            "box": {"x1": 1.5, "y1": 2.0, "x2": 30.0, "y2": 40.0},
            "label": {"wikidata_id": "Q726", "name": "Horse", "url": "https://www.wikidata.org/wiki/Q726"},
            "viewer": None,
        }
    ]
    assert data["people_without_face"] == [{"id": untagged.id, "name": "Untagged Person"}]


@pytest.mark.django_db
def test_annotation_labels_follow_language_and_configured_wikidata(
    detection_model: ObjectDetectionModel, settings: Any
) -> None:
    settings.WIKIDATA_BASE_URL = "https://wikibase.ajapaik.ee/"
    photo = _make_photo()
    _make_object(photo, _make_user("label_author"), detection_model)

    response = APIClient().get(f"/api/v2/photos/{photo.id}/annotations/", HTTP_ACCEPT_LANGUAGE="et")

    assert response.json()["objects"][0]["label"] == {
        "wikidata_id": "Q726",
        "name": "Hobune",
        "url": "https://wikibase.ajapaik.ee/wiki/Q726",
    }


@pytest.mark.django_db
def test_annotations_show_the_viewers_own_contributions_without_extra_queries_per_annotation(
    detection_model: ObjectDetectionModel,
) -> None:
    viewer = _make_user("annotation_viewer")
    other = _make_user("annotation_other")
    photo = _make_photo()
    person = _make_person("Suggested Person")
    face = _make_face(photo)
    FaceRecognitionUserSuggestion.objects.create(rectangle=face, subject_album=person, user=viewer.profile)
    FaceRecognitionRectangleSubjectDataSuggestion.objects.create(
        face_recognition_rectangle=face, proposer=viewer.profile, age=AgeGroup.CHILD, gender=Gender.FEMALE
    )
    FaceRecognitionRectangleFeedback.objects.create(
        rectangle=face, user=viewer.profile, is_correct=True, is_correct_person=False, alternative_subject=person
    )
    own = _make_object(photo, viewer, detection_model)
    others = _make_object(photo, other, detection_model)
    ObjectAnnotationFeedback.objects.create(object_detection_annotation=others, user=viewer.profile, confirmation=False)
    client = _client_for(viewer)
    url = f"/api/v2/photos/{photo.id}/annotations/"

    data = client.get(url).json()

    assert data["faces"][0]["viewer"] == {
        "subject": {"id": person.id, "name": "Suggested Person"},
        "subject_data": {"age": "child", "gender": "female"},
        "feedback": {
            "is_face": True,
            "is_correct_subject": False,
            "alternative_subject": {"id": person.id, "name": "Suggested Person"},
        },
    }
    assert [item["viewer"] for item in data["objects"]] == [
        {"can_edit": True, "feedback": None},
        {"can_edit": False, "feedback": {"is_correct": False, "alternative_label": None}},
    ]
    assert own.id == data["objects"][0]["id"]

    with CaptureQueriesContext(connection) as few:
        client.get(url)
    for _ in range(3):
        _make_face(photo, subject_consensus=_make_person(get_random_string(8)))
        _make_object(photo, other, detection_model)
    with CaptureQueriesContext(connection) as many:
        client.get(url)
    assert len(many) == len(few)


@pytest.mark.django_db
def test_annotations_of_unknown_photo_are_not_found() -> None:
    assert APIClient().get("/api/v2/photos/999999/annotations/").status_code == 404


@pytest.mark.django_db
def test_adding_a_face_records_subject_and_subject_data() -> None:
    user = _make_user("face_adder")
    photo = _make_photo()
    person = _make_person("Jaan Tamm")

    response = _client_for(user).post(
        f"/api/v2/photos/{photo.id}/face-annotations/",
        {"box": {"x1": 10, "y1": 20, "x2": 50, "y2": 80}, "subject_id": person.id,
         "subject_data": {"age": None, "gender": "male"}},
        format="json",
    )

    assert response.status_code == 201
    data = response.json()
    assert data["box"] == {"x1": 10, "y1": 20, "x2": 50, "y2": 80}
    assert data["subject"] == {"id": person.id, "name": "Jaan Tamm", "source": "consensus"}
    assert data["subject_data"] == {"age": None, "gender": "male"}
    assert data["viewer"]["subject"] == {"id": person.id, "name": "Jaan Tamm"}
    rectangle = FaceRecognitionRectangle.objects.get(pk=data["id"])
    assert rectangle.decode_coordinates() == [20, 50, 80, 10]
    assert (rectangle.user_id, rectangle.subject_consensus_id) == (user.id, person.id)
    assert AlbumPhoto.objects.filter(album=person, photo=photo, type=AlbumPhoto.FACE_TAGGED).exists()
    assert sorted(Points.objects.filter(user=user.profile).values_list("action", "points")) == sorted(
        [(Points.SUGGESTION_SUBJECT_GENDER, 20), (Points.CONFIRM_SUBJECT, 75)]
    )
    photo.refresh_from_db()
    assert photo.annotation_count == 1


@pytest.mark.django_db
@pytest.mark.parametrize(
    "payload",
    [
        {"box": {"x1": 50, "y1": 20, "x2": 10, "y2": 80}},
        {"box": {"x1": -1, "y1": 20, "x2": 10, "y2": 80}},
        {"box": {"x1": 1, "y1": 2, "x2": 10, "y2": 80}, "subject_data": {"age": "teen", "gender": None}},
    ],
)
def test_adding_a_face_rejects_invalid_input(payload: dict[str, Any]) -> None:
    photo = _make_photo()

    response = _client_for(_make_user("face_invalid")).post(
        f"/api/v2/photos/{photo.id}/face-annotations/", payload, format="json"
    )

    assert response.status_code == 400
    assert not FaceRecognitionRectangle.objects.exists()


@pytest.mark.django_db
def test_adding_a_face_requires_a_registered_user_and_a_person_album() -> None:
    photo = _make_photo()
    album = Album.objects.create(name="Not a person", atype=Album.CURATED)
    box = {"x1": 1, "y1": 2, "x2": 10, "y2": 20}
    url = f"/api/v2/photos/{photo.id}/face-annotations/"

    assert APIClient().post(url, {"box": box}, format="json").status_code == 401
    response = _client_for(_make_user("face_wrong_album")).post(
        url, {"box": box, "subject_id": album.id}, format="json"
    )
    assert response.status_code == 400
    assert "subject_id" in response.json()


@pytest.mark.django_db
def test_changing_a_face_subject_follows_the_majority_with_newest_winning_ties() -> None:
    photo = _make_photo()
    first, second = _make_person("First Person"), _make_person("Second Person")
    face = _make_face(photo)
    url = f"/api/v2/face-annotations/{face.id}/"

    _client_for(_make_user("majority_a")).patch(url, {"subject_id": first.id}, format="json")
    response = _client_for(_make_user("majority_b")).patch(url, {"subject_id": second.id}, format="json")

    assert response.status_code == 200
    assert response.json()["subject"]["id"] == second.id
    assert list(AlbumPhoto.objects.filter(photo=photo).values_list("album_id", flat=True)) == [second.id]

    response = _client_for(_make_user("majority_c")).patch(url, {"subject_id": first.id}, format="json")

    assert response.json()["subject"]["id"] == first.id
    assert get_consensus_subject_id(face) == first.id
    assert list(AlbumPhoto.objects.filter(photo=photo).values_list("album_id", flat=True)) == [first.id]


@pytest.mark.django_db
def test_changing_face_subject_data_uses_other_users_majority() -> None:
    photo = _make_photo()
    face = _make_face(photo)
    for username in ("gender_a", "gender_b"):
        FaceRecognitionRectangleSubjectDataSuggestion.objects.create(
            face_recognition_rectangle=face, proposer=_make_user(username).profile,
            age=AgeGroup.CHILD, gender=Gender.FEMALE,
        )
    url = f"/api/v2/face-annotations/{face.id}/"
    client = _client_for(_make_user("gender_c"))

    assert client.patch(url, {}, format="json").status_code == 400
    response = client.patch(url, {"subject_data": {"age": "adult", "gender": "male"}}, format="json")

    assert response.status_code == 200
    assert response.json()["subject_data"] == {"age": "child", "gender": "female"}
    assert response.json()["viewer"]["subject_data"] == {"age": "adult", "gender": "male"}


@pytest.mark.django_db
def test_any_registered_user_can_remove_a_face() -> None:
    photo = _make_photo()
    person = _make_person("Removed Person")
    face = _make_face(photo, subject_consensus=person, user=_make_user("face_owner").profile)
    AlbumPhoto.objects.create(album=person, photo=photo, type=AlbumPhoto.FACE_TAGGED)
    photo.annotation_count = 1
    photo.light_save()
    url = f"/api/v2/face-annotations/{face.id}/"

    assert APIClient().delete(url).status_code == 401
    assert _client_for(_make_user("face_remover")).delete(url).status_code == 204

    face.refresh_from_db()
    assert face.deleted is not None
    assert not AlbumPhoto.objects.filter(album=person, photo=photo).exists()
    photo.refresh_from_db()
    assert photo.annotation_count == 0
    assert _client_for(_make_user("face_remover_2")).delete(url).status_code == 404


@pytest.mark.django_db
def test_face_feedback_replaces_the_users_earlier_feedback() -> None:
    user = _make_user("face_feedback")
    photo = _make_photo()
    person = _make_person("Alternative")
    face = _make_face(photo)
    url = f"/api/v2/face-annotations/{face.id}/feedback/"
    client = _client_for(user)

    client.put(url, {"is_face": False}, format="json")
    response = client.put(
        url, {"is_face": True, "is_correct_subject": False, "alternative_subject_id": person.id}, format="json"
    )

    assert response.status_code == 200
    assert response.json()["viewer"]["feedback"] == {
        "is_face": True,
        "is_correct_subject": False,
        "alternative_subject": {"id": person.id, "name": "Alternative"},
    }
    assert FaceRecognitionRectangleFeedback.objects.filter(rectangle=face, user=user.profile).count() == 1
    photo.refresh_from_db()
    assert photo.latest_annotation is not None


@pytest.mark.django_db
def test_adding_an_object_stores_the_wikidata_label(detection_model: ObjectDetectionModel) -> None:
    user = _make_user("object_adder")
    photo = _make_photo()

    response = _client_for(user).post(
        f"/api/v2/photos/{photo.id}/object-annotations/",
        {"box": {"x1": 1.5, "y1": 2, "x2": 30, "y2": 40}, "wikidata_id": "Q726"},
        format="json",
    )

    assert response.status_code == 201
    data = response.json()
    assert (data["box"], data["label"]["wikidata_id"], data["origin"]) == (
        {"x1": 1.5, "y1": 2.0, "x2": 30.0, "y2": 40.0},
        "Q726",
        "user",
    )
    assert data["viewer"] == {"can_edit": True, "feedback": None}
    annotation = ObjectDetectionAnnotation.objects.get(pk=data["id"])
    assert (annotation.user_id, annotation.detected_object.translations) == (user.id, TRANSLATIONS)
    photo.refresh_from_db()
    assert photo.annotation_count == 1


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("wikidata_id", "lookup_error", "status_code"),
    [("horse", None, 400), ("Q1", KeyError("Q1"), 400), ("Q726", requests.ConnectionError(), 503)],
)
def test_adding_an_object_reports_bad_or_unreachable_wikidata_items(
    detection_model: ObjectDetectionModel, wikidata_id: str, lookup_error: Exception | None, status_code: int
) -> None:
    photo = _make_photo()

    with patch(LABEL_LOOKUP, side_effect=lookup_error):
        response = _client_for(_make_user("object_bad_label")).post(
            f"/api/v2/photos/{photo.id}/object-annotations/",
            {"box": {"x1": 1, "y1": 2, "x2": 30, "y2": 40}, "wikidata_id": wikidata_id},
            format="json",
        )

    assert response.status_code == status_code
    assert not ObjectDetectionAnnotation.objects.exists()


@pytest.mark.django_db
def test_only_the_author_can_relabel_an_object_within_a_day(detection_model: ObjectDetectionModel) -> None:
    author = _make_user("object_relabel_author")
    annotation = _make_object(_make_photo(), author, detection_model)
    url = f"/api/v2/object-annotations/{annotation.id}/"

    assert _client_for(_make_user("object_relabel_other")).patch(url, {"wikidata_id": "Q144"}, format="json").status_code == 403
    response = _client_for(author).patch(url, {"wikidata_id": "Q144"}, format="json")
    assert response.status_code == 200
    assert response.json()["label"]["wikidata_id"] == "Q144"

    ObjectDetectionAnnotation.objects.filter(pk=annotation.pk).update(created_on=timezone.now() - timedelta(hours=25))
    assert _client_for(author).patch(url, {"wikidata_id": "Q726"}, format="json").status_code == 403
    annotation.refresh_from_db()
    assert annotation.detected_object.wikidata_id == "Q144"


@pytest.mark.django_db
def test_any_registered_user_can_remove_an_object(detection_model: ObjectDetectionModel) -> None:
    photo = _make_photo()
    annotation = _make_object(photo, _make_user("object_owner"), detection_model)

    response = _client_for(_make_user("object_remover")).delete(f"/api/v2/object-annotations/{annotation.id}/")

    assert response.status_code == 204
    annotation.refresh_from_db()
    assert annotation.deleted_on is not None
    photo.refresh_from_db()
    assert photo.annotation_count == 0


@pytest.mark.django_db
def test_object_feedback_can_be_set_and_removed(detection_model: ObjectDetectionModel) -> None:
    user = _make_user("object_feedback")
    annotation = _make_object(_make_photo(), _make_user("object_feedback_author"), detection_model)
    url = f"/api/v2/object-annotations/{annotation.id}/feedback/"
    client = _client_for(user)

    client.put(url, {"is_correct": True}, format="json")
    response = client.put(url, {"is_correct": False, "alternative_wikidata_id": "Q144"}, format="json")

    assert response.status_code == 200
    assert response.json()["viewer"]["feedback"] == {
        "is_correct": False,
        "alternative_label": {"wikidata_id": "Q144", "name": "Horse", "url": "https://www.wikidata.org/wiki/Q144"},
    }
    assert ObjectAnnotationFeedback.objects.filter(user=user.profile).count() == 1

    response = client.delete(url)
    assert response.status_code == 200
    assert response.json()["viewer"]["feedback"] is None
    assert not ObjectAnnotationFeedback.objects.exists()
