import json
from typing import Any

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import Photo

LEGACY_URL = "/photo-selection/"
URL = "/api/v2/me/photo-selection/"
PHOTOS_URL = "/api/v2/me/photo-selection/photos/"
TARTU = {"sw_lat": 58.3, "sw_lon": 26.6, "ne_lat": 58.4, "ne_lon": 26.8}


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


def _legacy_post(client: Client, data: dict[str, Any]) -> dict[str, Any]:
    return json.loads(client.post(LEGACY_URL, data).content)


@pytest.mark.django_db
def test_legacy_selection_toggles_adds_removes_and_clears() -> None:
    client = Client()
    client.force_login(_make_user("legacy_selector"))

    assert json.loads(client.get(LEGACY_URL).content) == {"photo_selection": [], "ts": 0}
    assert _legacy_post(client, {"photo_id": "5"})["photo_selection"] == [5]
    assert _legacy_post(client, {"photo_id": "5"})["photo_selection"] == []
    assert _legacy_post(client, {"selection": "[3, \"1\", \"x\"]", "action": "add"})["photo_selection"] == [1, 3]
    assert _legacy_post(client, {"selection": "[3, 4]"})["photo_selection"] == [1, 4]
    assert _legacy_post(client, {"photo_id": "4", "action": "remove"})["photo_selection"] == [1]
    response = _legacy_post(client, {"photo_id": "1", "action": "add"})
    assert response["photo_selection"] == [1]
    assert response["ts"] > 0
    assert client.session["photo_selection"] == [1]
    assert _legacy_post(client, {"clear": "1"})["photo_selection"] == []


@pytest.mark.django_db
def test_legacy_selection_reads_string_ids_from_older_sessions() -> None:
    client = Client()
    client.force_login(_make_user("legacy_old_session"))
    session = client.session
    session["photo_selection"] = ["7", "2", "bad"]
    session.save()

    assert json.loads(client.get(LEGACY_URL).content)["photo_selection"] == [2, 7]
    assert _legacy_post(client, {"photo_id": "3", "action": "add"})["photo_selection"] == [2, 3, 7]


@pytest.mark.django_db
def test_v2_selection_adds_removes_and_clears() -> None:
    first, second, third = (_make_photo() for _ in range(3))
    client = _client_for(_make_user("v2_selector"))

    assert client.get(URL).json() == {"photo_ids": [], "updated_at": None}
    response = client.patch(URL, {"add": [third.id, first.id, second.id]}, format="json")
    assert response.status_code == 200
    assert response.json()["photo_ids"] == [first.id, second.id, third.id]
    assert response.json()["updated_at"] is not None
    changed = client.patch(URL, {"add": [first.id], "remove": [first.id, second.id, 999999]}, format="json")
    assert changed.json()["photo_ids"] == [third.id]
    assert client.delete(URL).json()["photo_ids"] == []
    assert client.get(URL).json()["photo_ids"] == []


@pytest.mark.django_db
@pytest.mark.parametrize("payload", [{}, {"add": [], "remove": []}, {"add": [999999]}, {"remove": ["x"]}])
def test_v2_selection_rejects_invalid_changes(payload: dict[str, Any]) -> None:
    response = _client_for(_make_user("v2_bad_selector")).patch(URL, payload, format="json")

    assert response.status_code == 400


@pytest.mark.django_db
def test_v2_selection_is_for_registered_users_only() -> None:
    assert APIClient().get(URL).status_code == 401
    assert APIClient().patch(URL, {"add": [1]}, format="json").status_code == 401
    assert APIClient().get(PHOTOS_URL).status_code == 401


@pytest.mark.django_db
def test_v2_and_legacy_share_the_selection() -> None:
    legacy_photo, v2_photo = _make_photo(), _make_photo()
    client = _client_for(_make_user("shared_selector"))

    client.post(LEGACY_URL, {"photo_id": str(legacy_photo.id), "action": "add"})
    client.patch(URL, {"add": [v2_photo.id]}, format="json")

    assert client.get(URL).json()["photo_ids"] == [legacy_photo.id, v2_photo.id]
    assert json.loads(client.get(LEGACY_URL).content)["photo_selection"] == [legacy_photo.id, v2_photo.id]


@pytest.mark.django_db
def test_v2_selection_photos_lists_selected_photo_cards() -> None:
    first, second = _make_photo(), _make_photo()
    _make_photo()
    client = _client_for(_make_user("v2_selection_viewer"))
    client.patch(URL, {"add": [second.id, first.id]}, format="json")
    second.delete()

    response = client.get(PHOTOS_URL)

    assert response.status_code == 200
    assert [photo["id"] for photo in response.json()["results"]] == [first.id]
    assert response.json()["results"][0]["viewer"] == {"liked": False, "selected": True}


@pytest.mark.django_db
def test_v2_gallery_map_and_detail_show_whether_photos_are_selected() -> None:
    selected = _make_photo(lat=58.38, lon=26.72)
    other = _make_photo(lat=58.38, lon=26.72)
    client = _client_for(_make_user("v2_selected_viewer"))
    client.patch(URL, {"add": [selected.id]}, format="json")

    for response in (client.get("/api/v2/photos/"), client.get("/api/v2/map/photos/", TARTU)):
        viewers = {photo["id"]: photo["viewer"]["selected"] for photo in response.json()["results"]}
        assert viewers == {selected.id: True, other.id: False}
    assert client.get(f"/api/v2/photos/{selected.id}/").json()["viewer"]["selected"] is True
    assert client.get(f"/api/v2/photos/{other.id}/").json()["viewer"]["selected"] is False
    assert APIClient().get("/api/v2/photos/").json()["results"][0]["viewer"] is None
