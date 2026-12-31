import json
from typing import Any

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils.crypto import get_random_string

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
    # Each submit also upvotes every transcription with the same text, including the submitter's own.
    assert sorted(TranscriptionFeedback.objects.values_list("user_id", flat=True)) == sorted(
        [author.profile.pk, author.profile.pk, other.profile.pk]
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
