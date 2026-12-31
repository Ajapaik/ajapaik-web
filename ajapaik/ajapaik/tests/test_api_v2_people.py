import json
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.test import Client, override_settings
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import Album


SIMPLE_STATIC_SETTINGS = {
    "STORAGES": {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
}


@pytest.fixture(autouse=True)
def _no_search_index() -> Any:
    with patch("ajapaik.ajapaik.models.connections"):
        yield


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_login(user)
    return client


def _make_person(name: str, **fields: Any) -> Album:
    return Album.objects.create(name=name, atype=Album.PERSON, **fields)


@pytest.mark.django_db
@override_settings(**SIMPLE_STATIC_SETTINGS)
def test_legacy_add_subject_creates_a_public_open_person_album() -> None:
    user = _make_user("legacy_person_creator")
    client = Client()
    client.force_login(user)

    response = client.post(
        "/face-recognition/add-subject/",
        {"name": "Jaan Tamm", "date_of_birth": "1901-02-03", "gender": Album.MALE, "description": "Teacher"},
    )

    assert response.status_code == 201
    person = Album.objects.get(name="Jaan Tamm")
    assert (person.atype, person.is_public, person.open, person.profile_id) == (Album.PERSON, True, True, user.id)
    assert (str(person.date_of_birth), person.gender, person.description) == ("1901-02-03", Album.MALE, "Teacher")
    assert str(person.pk) in response.content.decode()


@pytest.mark.django_db
@override_settings(**SIMPLE_STATIC_SETTINGS)
def test_legacy_add_subject_rejects_missing_name() -> None:
    client = Client()
    client.force_login(_make_user("legacy_person_invalid"))

    assert client.post("/face-recognition/add-subject/", {"name": ""}).status_code == 400
    assert not Album.objects.exists()


@pytest.mark.django_db
def test_legacy_subject_autocomplete_returns_people_with_gender() -> None:
    _make_person("Mari Maasikas", gender=Album.FEMALE)
    _make_person("Mari Tamm")
    Album.objects.create(name="Mari album", atype=Album.CURATED)
    client = Client()
    client.force_login(_make_user("legacy_person_search"))

    response = client.get("/autocomplete/subject-album-autocomplete/", {"q": "mari"})

    assert sorted(result["text"] for result in json.loads(response.content)["results"]) == [
        "Mari Maasikas;0",
        "Mari Tamm;-1",
    ]
    assert json.loads(Client().get("/autocomplete/subject-album-autocomplete/", {"q": "mari"}).content)["results"] == []


@pytest.mark.django_db
def test_people_are_searched_by_name_in_any_language() -> None:
    maasikas = _make_person("Mari Maasikas", gender=Album.FEMALE, date_of_birth="1900-01-02", is_public_figure=True)
    tamm = _make_person("Mari Tamm", description="Teacher")
    Album.objects.filter(pk=tamm.pk).update(name_ru="???? ????")
    _make_person("Jaan Tamm")
    Album.objects.create(name="Mari album", atype=Album.CURATED)
    client = _client_for(_make_user("person_searcher"))

    response = client.get("/api/v2/people/", {"search": "mari"})

    assert response.status_code == 200
    assert response.json() == {
        "count": 2,
        "next": None,
        "previous": None,
        "results": [
            {
                "id": maasikas.id,
                "name": "Mari Maasikas",
                "date_of_birth": "1900-01-02",
                "gender": "female",
                "is_public_figure": True,
                "description": None,
                "photo_count": 0,
            },
            {
                "id": tamm.id,
                "name": "Mari Tamm",
                "date_of_birth": None,
                "gender": None,
                "is_public_figure": False,
                "description": "Teacher",
                "photo_count": 0,
            },
        ],
    }
    assert [person["id"] for person in client.get("/api/v2/people/", {"search": "????"}).json()["results"]] == [tamm.id]
    assert client.get("/api/v2/people/").json()["count"] == 3


@pytest.mark.django_db
def test_people_require_a_registered_user() -> None:
    assert APIClient().get("/api/v2/people/", {"search": "mari"}).status_code == 401
    assert APIClient().post("/api/v2/people/", {"name": "Jaan Tamm"}, format="json").status_code == 401


@pytest.mark.django_db
def test_adding_a_person_creates_a_public_open_person_album() -> None:
    user = _make_user("person_creator")

    response = _client_for(user).post(
        "/api/v2/people/",
        {"name": "  Jaan Tamm ", "date_of_birth": "1901-02-03", "gender": "male", "description": ""},
        format="json",
    )

    assert response.status_code == 201
    person = Album.objects.get(pk=response.json()["id"])
    assert response.json() == {
        "id": person.id,
        "name": "Jaan Tamm",
        "date_of_birth": "1901-02-03",
        "gender": "male",
        "is_public_figure": False,
        "description": None,
        "photo_count": 0,
    }
    assert (person.atype, person.is_public, person.open, person.profile_id, person.gender) == (
        Album.PERSON, True, True, user.id, Album.MALE,
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "payload", [{"name": ""}, {"name": "X" * 256}, {"name": "Jaan", "gender": "unknown"}, {"name": "Jaan", "date_of_birth": "soon"}]
)
def test_adding_a_person_rejects_invalid_input(payload: dict[str, Any]) -> None:
    response = _client_for(_make_user("person_invalid")).post("/api/v2/people/", payload, format="json")

    assert response.status_code == 400
    assert not Album.objects.exists()
