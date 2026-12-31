import json
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from functools import reduce
from operator import or_

from django.conf import settings
from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo, Points, Profile
from ajapaik.ajapaik_face_recognition.models import (
    FaceRecognitionRectangle,
    FaceRecognitionRectangleFeedback,
    FaceRecognitionRectangleSubjectDataSuggestion,
    FaceRecognitionUserSuggestion,
)

SUBJECT_SUGGESTION_POINTS = 75


@dataclass(frozen=True)
class NewPerson:
    name: str
    date_of_birth: date | None = None
    gender: int | None = None
    is_public_figure: bool = False
    description: str | None = None


@dataclass(frozen=True)
class FaceBox:
    """A face in pixels of the original image; (x1, y1) is the top left corner."""

    x1: int
    y1: int
    x2: int
    y2: int


@dataclass(frozen=True)
class SubjectData:
    """Age and gender of a depicted person, as ``AGE`` and ``GENDER`` choices; None when not given."""

    age: int | None
    gender: int | None


@dataclass(frozen=True)
class SubjectSuggestionResult:
    suggestion: FaceRecognitionUserSuggestion
    points: int
    linked_photo_to_subject: bool


@dataclass(frozen=True)
class FaceFeedback:
    is_face: bool
    is_correct_subject: bool | None
    alternative_subject: Album | None


@dataclass(frozen=True)
class FaceViewerState:
    """The current user's latest contributions to a face annotation."""

    subject: Album | None
    subject_data: FaceRecognitionRectangleSubjectDataSuggestion | None
    feedback: FaceRecognitionRectangleFeedback | None


@dataclass(frozen=True)
class FaceAnnotation:
    rectangle: FaceRecognitionRectangle
    viewer: FaceViewerState | None


def get_face_box(rectangle: FaceRecognitionRectangle) -> FaceBox:
    top, right, bottom, left = rectangle.decode_coordinates()
    return FaceBox(x1=left, y1=top, x2=right, y2=bottom)


def create_face_rectangle(photo: Photo, box: FaceBox, author_id: int) -> FaceRecognitionRectangle:
    rectangle = FaceRecognitionRectangle.objects.create(
        photo=photo,
        # Stored as (top, right, bottom, left).
        coordinates=json.dumps([box.y1, box.x2, box.y2, box.x1]),
        user_id=author_id,
        origin=FaceRecognitionRectangle.USER,
    )

    if photo.first_annotation is None:
        photo.first_annotation = rectangle.created
    photo.latest_annotation = rectangle.created
    photo.annotation_count += 1
    photo.light_save(update_fields=["first_annotation", "latest_annotation", "annotation_count"])

    return rectangle


def get_consensus_subject_id(rectangle: FaceRecognitionRectangle) -> int | None:
    """The person most users currently suggest for the face; on a tie, the most recently suggested one."""
    latest_suggestions = (
        FaceRecognitionUserSuggestion.objects.filter(rectangle=rectangle)
        .order_by("user", "-created")
        .distinct("user")
        .values_list("subject_album_id", "created")
    )
    votes: Counter[int] = Counter()
    newest: dict[int, datetime] = {}
    for subject_id, created in latest_suggestions:
        votes[subject_id] += 1
        newest[subject_id] = max(created, newest.get(subject_id, created))

    if not votes:
        return None

    return max(votes, key=lambda subject_id: (votes[subject_id], newest[subject_id]))


@transaction.atomic
def suggest_subject(
    profile: Profile, rectangle: FaceRecognitionRectangle, subject: Album
) -> SubjectSuggestionResult:
    """Record who the user thinks is on the face, and keep the consensus person's album linked to the photo."""
    suggestion = FaceRecognitionUserSuggestion.objects.create(
        subject_album=subject,
        rectangle=rectangle,
        user=profile,
        origin=FaceRecognitionUserSuggestion.USER,
    )

    consensus_id = get_consensus_subject_id(rectangle)
    linked_photo_to_subject = False
    if consensus_id != rectangle.subject_consensus_id:
        if rectangle.subject_consensus_id is not None:
            AlbumPhoto.objects.filter(album_id=rectangle.subject_consensus_id, photo_id=rectangle.photo_id).delete()
        consensus_album = Album.objects.get(pk=consensus_id)
        if not consensus_album.photos.filter(id=rectangle.photo_id).exists():
            AlbumPhoto(
                photo=rectangle.photo,
                album=consensus_album,
                type=AlbumPhoto.FACE_TAGGED,
                profile=profile,
            ).save()
            consensus_album.save()
            linked_photo_to_subject = True

    rectangle.subject_consensus_id = consensus_id

    Points(
        user=profile,
        action=Points.CONFIRM_SUBJECT,
        points=SUBJECT_SUGGESTION_POINTS,
        photo=rectangle.photo,
        subject_confirmation=suggestion,
        annotation=rectangle,
        created=timezone.now(),
    ).save()

    rectangle.save()

    return SubjectSuggestionResult(
        suggestion=suggestion, points=SUBJECT_SUGGESTION_POINTS, linked_photo_to_subject=linked_photo_to_subject
    )


def add_subject_data(profile: Profile, rectangle: FaceRecognitionRectangle, subject_data: SubjectData) -> int:
    """Record the user's age and gender suggestion; returns the points awarded."""
    return rectangle.add_subject_data(profile=profile, age=subject_data.age, gender=subject_data.gender)


@transaction.atomic
def add_face_annotation(
    profile: Profile,
    photo: Photo,
    box: FaceBox,
    subject: Album | None = None,
    subject_data: SubjectData | None = None,
) -> FaceRecognitionRectangle:
    rectangle = create_face_rectangle(photo, box, profile.id)
    update_face_annotation(profile, rectangle, subject=subject, subject_data=subject_data)
    return rectangle


@transaction.atomic
def update_face_annotation(
    profile: Profile,
    rectangle: FaceRecognitionRectangle,
    subject: Album | None = None,
    subject_data: SubjectData | None = None,
) -> None:
    if subject_data is not None:
        add_subject_data(profile, rectangle, subject_data)
    if subject is not None:
        suggest_subject(profile, rectangle, subject)


@transaction.atomic
def remove_face_annotation(rectangle: FaceRecognitionRectangle) -> None:
    """Soft-delete the face; the person's album keeps the photo only while another face on it shows them."""
    photo = rectangle.photo
    consensus = rectangle.subject_consensus
    if (
        consensus
        and not FaceRecognitionRectangle.objects.filter(photo=photo, subject_consensus=consensus)
        .exclude(id=rectangle.id)
        .exclude(deleted__isnull=False)
        .exists()
    ):
        for album_photo in AlbumPhoto.objects.filter(photo=photo, album=consensus):
            album_photo.delete()
        consensus.set_calculated_fields()
        consensus.save()

    rectangle.deleted = date.today()
    rectangle.save()

    if photo.annotation_count is not None and photo.annotation_count > 0:
        photo.annotation_count -= 1
        if photo.annotation_count == 0:
            photo.first_annotation = None
            photo.latest_annotation = None

        photo.light_save(update_fields=["annotation_count", "first_annotation", "latest_annotation"])


def set_face_feedback(
    profile: Profile, rectangle: FaceRecognitionRectangle, feedback: FaceFeedback
) -> FaceRecognitionRectangleFeedback:
    """Store the user's opinion of the face annotation, replacing their earlier one."""
    stored = FaceRecognitionRectangleFeedback.objects.filter(user=profile, rectangle=rectangle).first()
    if stored is None:
        stored = FaceRecognitionRectangleFeedback(user=profile, rectangle=rectangle)

    stored.is_correct = feedback.is_face
    if feedback.is_correct_subject is not None:
        stored.is_correct_person = feedback.is_correct_subject
    stored.alternative_subject = feedback.alternative_subject
    stored.save()

    photo = rectangle.photo
    if photo.first_annotation is None:
        photo.first_annotation = stored.modified
    photo.latest_annotation = stored.modified
    photo.light_save(update_fields=["first_annotation", "latest_annotation"])

    return stored


def get_face_annotations(
    rectangles: list[FaceRecognitionRectangle], profile: Profile | None
) -> list[FaceAnnotation]:
    """Attach the current user's latest subject, subject data and feedback, with one query each."""
    if profile is None:
        return [FaceAnnotation(rectangle=rectangle, viewer=None) for rectangle in rectangles]

    subjects = {
        suggestion.rectangle_id: suggestion.subject_album
        for suggestion in FaceRecognitionUserSuggestion.objects.filter(rectangle__in=rectangles, user=profile)
        .order_by("rectangle_id", "-created")
        .distinct("rectangle_id")
        .select_related("subject_album")
    }
    subject_data = {
        suggestion.face_recognition_rectangle_id: suggestion
        for suggestion in FaceRecognitionRectangleSubjectDataSuggestion.objects.filter(
            face_recognition_rectangle__in=rectangles, proposer=profile
        )
        .order_by("face_recognition_rectangle_id", "-created")
        .distinct("face_recognition_rectangle_id")
    }
    feedback = {
        item.rectangle_id: item
        for item in FaceRecognitionRectangleFeedback.objects.filter(rectangle__in=rectangles, user=profile)
        .order_by("rectangle_id", "-created")
        .distinct("rectangle_id")
        .select_related("alternative_subject")
    }

    return [
        FaceAnnotation(
            rectangle=rectangle,
            viewer=FaceViewerState(
                subject=subjects.get(rectangle.id),
                subject_data=subject_data.get(rectangle.id),
                feedback=feedback.get(rectangle.id),
            ),
        )
        for rectangle in rectangles
    ]


def search_people(query: str | None) -> QuerySet[Album]:
    """Person albums whose name contains the query in any translated language."""
    people = Album.objects.filter(atype=Album.PERSON)
    if query:
        people = people.filter(
            reduce(or_, (Q(**{f"name_{language}__icontains": query}) for language in settings.MODELTRANSLATION_LANGUAGES))
            | Q(name__icontains=query)
        )
    return people


def create_person(profile: Profile, person: NewPerson) -> Album:
    """A public person album that anyone may tag on faces."""
    album = Album(
        name=person.name,
        date_of_birth=person.date_of_birth,
        gender=person.gender,
        is_public_figure=person.is_public_figure,
        description=person.description,
        atype=Album.PERSON,
        is_public=True,
        open=True,
        profile=profile,
    )
    album.save()
    return album
