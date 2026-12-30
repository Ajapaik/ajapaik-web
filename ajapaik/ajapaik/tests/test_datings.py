import datetime
import json
from typing import Any

import pytest
from django.contrib.auth.models import User
from django.test import RequestFactory
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import Dating, DatingConfirmation, Photo, Points
from ajapaik.ajapaik_datings import views as datings_views


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo() -> Photo:
    photo = Photo(description="Old street")
    photo.light_save()
    return photo


def _make_dating(user: User, photo: Photo, raw: str = "1930") -> Dating:
    return Dating.objects.create(
        photo=photo,
        profile=user.profile,
        raw=raw,
        start=datetime.date(1930, 1, 1),
        end=datetime.date(1930, 12, 31),
    )


def _legacy_post(user: User, data: dict[str, Any]) -> Any:
    request = RequestFactory().post("/submit-dating/", data)
    request.user = user
    request.get_user = lambda: user
    return datings_views.submit_dating(request)


def _client_for(user: User, enforce_csrf: bool = False) -> APIClient:
    client = APIClient(enforce_csrf_checks=enforce_csrf)
    client.force_login(user)
    return client


def _datings_url(photo: Photo) -> str:
    return f"/api/v2/photos/{photo.id}/datings/"


def _confirm_url(dating: Dating) -> str:
    return f"/api/v2/datings/{dating.id}/confirmations/"


@pytest.mark.django_db
def test_legacy_submit_dating_adds_dating_once_and_updates_photo() -> None:
    user = _make_user("legacy_dater")
    photo = _make_photo()
    data = {"photo": photo.id, "raw": "1930", "start": "1930-01-01", "start_accuracy": "2"}

    first = _legacy_post(user, data)
    duplicate = _legacy_post(user, data)

    assert (first.status_code, first.content) == (200, b"OK")
    assert (duplicate.status_code, duplicate.content) == (400, b"Dating exists")
    dating = Dating.objects.get(photo=photo)
    assert (dating.profile, dating.start, dating.end, dating.start_accuracy) == (
        user.profile,
        datetime.date(1930, 1, 1),
        datetime.date(3000, 1, 1),
        Dating.YEAR,
    )
    photo.refresh_from_db()
    assert photo.dating_count == 1
    assert photo.first_dating == photo.latest_dating == dating.created
    assert Points.objects.filter(user=user.profile, action=Points.DATING, dating=dating).count() == 1


@pytest.mark.django_db
def test_legacy_submit_dating_confirms_others_but_not_own_or_twice() -> None:
    author = _make_user("legacy_author")
    confirmer = _make_user("legacy_confirmer")
    photo = _make_photo()
    dating = _make_dating(author, photo)

    own = _legacy_post(author, {"id": dating.id})
    first = _legacy_post(confirmer, {"id": dating.id})
    again = _legacy_post(confirmer, {"id": dating.id})
    invalid = _legacy_post(confirmer, {})

    assert (own.status_code, own.content) == (400, b"Already confirmed or confirming your own dating")
    assert (first.status_code, first.content) == (200, b"OK")
    assert again.status_code == 400
    assert (invalid.status_code, invalid.content) == (400, b"Invalid data")
    photo.refresh_from_db()
    assert photo.dating_count == 2
    assert Points.objects.filter(user=confirmer.profile, action=Points.DATING_CONFIRMATION).count() == 1


@pytest.mark.django_db
def test_legacy_get_datings_keeps_response_format() -> None:
    author = _make_user("legacy_list_author")
    viewer = _make_user("legacy_list_viewer")
    photo = _make_photo()
    dating = _make_dating(author, photo)
    DatingConfirmation.objects.create(confirmation_of=dating, profile=viewer.profile)
    request = RequestFactory().get(f"/datings/{photo.id}/")
    request.get_user = lambda: viewer

    data = json.loads(datings_views.get_datings(request, photo.id).content)
    missing = json.loads(datings_views.get_datings(request, photo.id + 1000).content)

    assert data == {
        "datings": [
            {
                "id": dating.id,
                "profile_id": author.profile.id,
                "comment": None,
                "full_name": author.profile.get_display_name,
                "confirmation_count": 1,
                "raw": "1930",
                "this_user_has_confirmed": True,
            }
        ]
    }
    assert missing == {}


@pytest.mark.django_db
def test_v2_photo_datings_are_public_to_read() -> None:
    author = _make_user("v2_dating_author")
    photo = _make_photo()
    older = _make_dating(author, photo, raw="1930")
    newer = _make_dating(author, photo, raw="1931")

    response = APIClient().get(_datings_url(photo))

    assert response.status_code == 200
    assert [item["id"] for item in response.data] == [older.id, newer.id]
    assert response.data[0]["this_user_has_confirmed"] is False
    assert response.data[0]["full_name"] == author.profile.get_display_name
    assert APIClient().get(f"/api/v2/photos/{photo.id + 1000}/datings/").status_code == 404


@pytest.mark.django_db
def test_v2_add_dating_validates_and_rejects_duplicates() -> None:
    user = _make_user("v2_dater")
    photo = _make_photo()
    client = _client_for(user)
    body = {"raw": "1930s", "start": "1930-01-01", "end": "1939-12-31", "start_accuracy": Dating.DECADE}

    assert APIClient().post(_datings_url(photo), body, format="json").status_code == 401
    assert _client_for(user, enforce_csrf=True).post(_datings_url(photo), body, format="json").status_code == 403
    assert client.post(_datings_url(photo), {"raw": "x"}, format="json").status_code == 400
    assert "start_accuracy" in client.post(
        _datings_url(photo), {**body, "start_accuracy": 9}, format="json"
    ).data

    created = client.post(_datings_url(photo), body, format="json")
    duplicate = client.post(_datings_url(photo), body, format="json")

    assert created.status_code == 201
    assert created.data["raw"] == "1930s"
    assert created.data["end"] == "1939-12-31"
    assert created.data["profile_id"] == user.profile.id
    assert created.data["confirmation_count"] == 0
    assert duplicate.status_code == 409
    assert Dating.objects.filter(photo=photo).count() == 1
    photo.refresh_from_db()
    assert photo.dating_count == 1


@pytest.mark.django_db
def test_v2_confirm_dating() -> None:
    author = _make_user("v2_confirm_author")
    confirmer = _make_user("v2_confirmer")
    photo = _make_photo()
    dating = _make_dating(author, photo)
    client = _client_for(confirmer)

    assert APIClient().post(_confirm_url(dating)).status_code == 401
    assert _client_for(author).post(_confirm_url(dating)).status_code == 403

    confirmed = client.post(_confirm_url(dating))

    assert confirmed.status_code == 201
    assert confirmed.data["confirmation_count"] == 1
    assert confirmed.data["this_user_has_confirmed"] is True
    assert client.post(_confirm_url(dating)).status_code == 409
    assert client.post(f"/api/v2/datings/{dating.id + 1000}/confirmations/").status_code == 404
    photo.refresh_from_db()
    assert photo.dating_count == 2
