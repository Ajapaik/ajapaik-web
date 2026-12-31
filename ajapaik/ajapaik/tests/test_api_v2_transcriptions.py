import json
from typing import Any

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import Photo, Transcription, TranscriptionFeedback

LEGACY_URL = "/api/v1/transcriptions/"
LEGACY_FEEDBACK_URL = "/api/v1/transcription-feedback/"


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo(**fields: Any) -> Photo:
    photo = Photo(description="Letter", **fields)
    photo.light_save()
    return photo


def _legacy_client(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def _legacy_submit(client: Client, photo: Photo, text: str) -> str:
    return json.loads(client.post(LEGACY_URL, {"photo": photo.id, "text": text}).content)["message"]


@pytest.mark.django_db
def test_legacy_transcription_submit_adds_updates_and_upvotes_same_text() -> None:
    author, other = _make_user("legacy_transcriber"), _make_user("legacy_upvoter")
    photo = _make_photo()
    author_client, other_client = _legacy_client(author), _legacy_client(other)

    assert _legacy_submit(author_client, photo, "Dear Anna") == "Transcription added, thank you!"
    photo.refresh_from_db()
    assert photo.transcription_count == 1
    assert photo.first_transcription is not None
    first_added = photo.first_transcription
    assert _legacy_submit(author_client, photo, "Dear Anne") == "Your transcription has been updated, thank you!"
    assert list(Transcription.objects.values_list("text", flat=True)) == ["Dear Anne"]
    assert _legacy_submit(other_client, photo, "Dear Anne") == (
        "This transcription already exists, previous transcription was upvoted, thank you!"
    )

    transcription = Transcription.objects.get()
    photo.refresh_from_db()
    assert (photo.transcription_count, photo.first_transcription) == (1, first_added)
    assert photo.latest_transcription == transcription.modified
    # Each submit also upvotes every transcription with the same text, including the submitter's own,
    # once per user (legacy added a duplicate on every submit).
    assert sorted(TranscriptionFeedback.objects.values_list("user_id", flat=True)) == sorted(
        [author.profile.pk, other.profile.pk]
    )


@pytest.mark.django_db
def test_legacy_transcriptions_list_sorted_by_feedback_and_feedback_once_per_user() -> None:
    first_author, second_author, voter = (_make_user(name) for name in ("legacy_t1", "legacy_t2", "legacy_voter"))
    photo = _make_photo()
    _legacy_submit(_legacy_client(first_author), photo, "First")
    _legacy_submit(_legacy_client(second_author), photo, "Second")
    second = Transcription.objects.get(text="Second")
    voter_client = _legacy_client(voter)

    feedback = json.loads(voter_client.post(LEGACY_FEEDBACK_URL, {"id": second.id}).content)
    again = json.loads(voter_client.post(LEGACY_FEEDBACK_URL, {"id": second.id}).content)
    listing = json.loads(Client().get(f"{LEGACY_URL}{photo.id}/").content)["transcriptions"]

    assert feedback == {"message": "Transcription feedback added, thank you!"}
    assert again == {"message": "You have already given feedback for this transcription"}
    assert [(item["text"], item["feedback_count"], item["user_name"]) for item in listing] == [
        ("Second", 2, second_author.profile.get_display_name),
        ("First", 1, first_author.profile.get_display_name),
    ]


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_login(user)
    return client


def _url(photo: Photo) -> str:
    return f"/api/v2/photos/{photo.id}/transcriptions/"


@pytest.mark.django_db
def test_v2_transcriptions_add_update_and_confirm_existing_text() -> None:
    author, other = _make_user("v2_transcriber"), _make_user("v2_same_text")
    photo = _make_photo()
    author_client, other_client = _client_for(author), _client_for(other)

    added = author_client.post(_url(photo), {"text": "Dear Anna"}, format="json")
    updated = author_client.post(_url(photo), {"text": "Dear Anne"}, format="json")
    confirmed = other_client.post(_url(photo), {"text": "Dear Anne"}, format="json")

    assert added.status_code == 201
    assert added.json()["status"] == "added"
    assert added.json()["transcription"] | {"created_at": None, "modified_at": None} == {
        "id": added.json()["transcription"]["id"],
        "text": "Dear Anna",
        "author": {"id": author.id, "display_name": author.profile.get_display_name,
                   "profile_url": author.profile.get_profile_url},
        "created_at": None,
        "modified_at": None,
        "confirmation_count": 1,
        "viewer": {"confirmed": True, "is_author": True},
    }
    assert (updated.status_code, updated.json()["status"], updated.json()["transcription"]["text"]) == (
        200, "updated", "Dear Anne"
    )
    assert (confirmed.status_code, confirmed.json()["status"]) == (200, "confirmed_existing")
    assert confirmed.json()["transcription"]["confirmation_count"] == 2
    assert confirmed.json()["transcription"]["viewer"] == {"confirmed": True, "is_author": False}
    assert Transcription.objects.count() == 1
    photo.refresh_from_db()
    assert photo.transcription_count == 1


@pytest.mark.django_db
def test_v2_transcriptions_list_most_confirmed_first_and_confirm_once() -> None:
    first_author, second_author, voter = (_make_user(name) for name in ("v2_t1", "v2_t2", "v2_voter"))
    photo = _make_photo()
    _client_for(first_author).post(_url(photo), {"text": "First"}, format="json")
    second_id = _client_for(second_author).post(_url(photo), {"text": "Second"}, format="json").json()["transcription"]["id"]
    voter_client = _client_for(voter)

    confirmed = voter_client.post(f"/api/v2/transcriptions/{second_id}/confirmations/")
    again = voter_client.post(f"/api/v2/transcriptions/{second_id}/confirmations/")
    listing = APIClient().get(_url(photo))

    assert confirmed.status_code == 201
    assert confirmed.json()["viewer"] == {"confirmed": True, "is_author": False}
    assert again.status_code == 409
    assert listing.status_code == 200
    assert [(item["text"], item["confirmation_count"], item["viewer"]) for item in listing.json()["results"]] == [
        ("Second", 2, None), ("First", 1, None)
    ]
    assert APIClient().post(f"/api/v2/transcriptions/{second_id}/confirmations/").status_code == 401
    assert voter_client.post("/api/v2/transcriptions/999999/confirmations/").status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize("payload", [{}, {"text": ""}, {"text": "x" * 5001}])
def test_v2_transcriptions_reject_invalid_text_and_anonymous_and_unknown_photo(payload: dict[str, Any]) -> None:
    photo = _make_photo()
    client = _client_for(_make_user("v2_bad_transcriber"))

    assert client.post(_url(photo), payload, format="json").status_code == 400
    assert APIClient().post(_url(photo), {"text": "Hi"}, format="json").status_code == 401
    assert client.get("/api/v2/photos/999999/transcriptions/").status_code == 404

