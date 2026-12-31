from dataclasses import dataclass
from enum import StrEnum

from django.db import transaction
from django.db.models import BooleanField, Count, Exists, OuterRef, QuerySet, Value

from ajapaik.ajapaik.models import Photo, Profile, Transcription, TranscriptionFeedback


class TranscriptionSubmissionStatus(StrEnum):
    ADDED = "added"
    UPDATED = "updated"
    # Another user had already submitted the same text; it was confirmed instead.
    CONFIRMED_EXISTING = "confirmed_existing"


@dataclass(frozen=True)
class TranscriptionSubmission:
    status: TranscriptionSubmissionStatus
    transcription: Transcription


class TranscriptionAlreadyConfirmed(Exception):
    pass


def get_photo_transcriptions(photo: Photo, profile: Profile | None) -> QuerySet[Transcription]:
    """Transcriptions of a photo, most confirmed first, then newest first.

    ``confirmation_count`` includes the author, who confirms their own text when submitting it.
    ``viewer_confirmed`` is False for anonymous visitors.
    """
    viewer_confirmed = (
        Exists(TranscriptionFeedback.objects.filter(transcription_id=OuterRef("pk"), user=profile))
        if profile is not None
        else Value(False, output_field=BooleanField())
    )
    return (
        Transcription.objects.filter(photo=photo)
        .select_related("user__user")
        .annotate(confirmation_count=Count("transcription", distinct=True), viewer_confirmed=viewer_confirmed)
        .order_by("-confirmation_count", "-created", "-id")
    )


def _confirm(profile: Profile, transcriptions: QuerySet[Transcription]) -> None:
    confirmed_ids = set(
        TranscriptionFeedback.objects.filter(user=profile, transcription__in=transcriptions).values_list(
            "transcription_id", flat=True
        )
    )
    TranscriptionFeedback.objects.bulk_create(
        TranscriptionFeedback(user=profile, transcription=each)
        for each in transcriptions
        if each.id not in confirmed_ids
    )


def submit_transcription(profile: Profile, photo: Photo, text: str) -> TranscriptionSubmission:
    """Add or update the user's transcription of a photo; one transcription per user and photo.

    When the text already exists, the existing transcriptions are confirmed instead. The submitter
    also confirms the transcriptions with their text, including their own.
    """
    with transaction.atomic():
        same_text = Transcription.objects.filter(photo=photo, text=text)
        if same_text.exists():
            status = TranscriptionSubmissionStatus.CONFIRMED_EXISTING
            result = same_text.filter(user=profile).first() or same_text.order_by("created", "id").first()
        else:
            result = Transcription.objects.filter(photo=photo, user=profile).first()
            if result is not None:
                status = TranscriptionSubmissionStatus.UPDATED
                result.text = text
                result.save()
                photo.latest_transcription = result.modified
            else:
                status = TranscriptionSubmissionStatus.ADDED
                result = Transcription.objects.create(user=profile, text=text, photo=photo)
                photo.latest_transcription = result.created
                if not photo.first_transcription:
                    photo.first_transcription = result.created
                photo.transcription_count += 1
            photo.light_save()
        _confirm(profile, same_text)
    return TranscriptionSubmission(status=status, transcription=result)


def confirm_transcription(profile: Profile, transcription: Transcription) -> None:
    # Older data has duplicate feedback rows, so get_or_create could fail with MultipleObjectsReturned.
    with transaction.atomic():
        if TranscriptionFeedback.objects.filter(user=profile, transcription=transcription).exists():
            raise TranscriptionAlreadyConfirmed
        TranscriptionFeedback.objects.create(user=profile, transcription=transcription)
