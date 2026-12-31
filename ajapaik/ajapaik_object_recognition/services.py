from dataclasses import dataclass
from datetime import date

import requests

from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo, Profile
from ajapaik.ajapaik_face_recognition.models import FaceRecognitionRectangle
from ajapaik.ajapaik_face_recognition.services import FaceAnnotation, get_face_annotations
from ajapaik.ajapaik_object_recognition.models import (
    ObjectAnnotationClass,
    ObjectAnnotationFeedback,
    ObjectDetectionAnnotation,
)
from ajapaik.ajapaik_object_recognition.object_annotation_utils import is_object_annotation_editable
from ajapaik.ajapaik_object_recognition.service.object_annotation.object_annotation_common_service import (
    get_saved_label,
)


class AnnotationNotEditable(Exception):
    """Only the author may change an object annotation, and only within 24 hours of adding it."""


class UnknownWikidataItem(Exception):
    """Wikidata has no labels for the given item id."""


class WikidataUnavailable(Exception):
    """Wikidata could not be reached to look up the labels of an item."""


@dataclass(frozen=True)
class ObjectBox:
    """An object in pixels of the original image; (x1, y1) is the top left corner."""

    x1: float
    y1: float
    x2: float
    y2: float


@dataclass(frozen=True)
class ObjectViewerState:
    can_edit: bool
    feedback: ObjectAnnotationFeedback | None


@dataclass(frozen=True)
class ObjectAnnotation:
    annotation: ObjectDetectionAnnotation
    viewer: ObjectViewerState | None


@dataclass(frozen=True)
class PhotoAnnotations:
    faces: list[FaceAnnotation]
    objects: list[ObjectAnnotation]
    people_without_face: list[Album]


def _get_label(wikidata_id: str) -> ObjectAnnotationClass:
    try:
        return get_saved_label(wikidata_id)
    except KeyError as exc:
        raise UnknownWikidataItem(wikidata_id) from exc
    except (requests.RequestException, ValueError) as exc:
        raise WikidataUnavailable(wikidata_id) from exc


def add_object_annotation(profile: Profile, photo: Photo, box: ObjectBox, wikidata_id: str) -> ObjectDetectionAnnotation:
    annotation = ObjectDetectionAnnotation.objects.create(
        photo=photo,
        x1=box.x1,
        x2=box.x2,
        y1=box.y1,
        y2=box.y2,
        detected_object=_get_label(wikidata_id),
        is_manual_detection=True,
        user=profile,
    )

    if photo.first_annotation is None:
        photo.first_annotation = annotation.created_on
    photo.latest_annotation = annotation.created_on
    photo.annotation_count += 1
    photo.light_save(update_fields=["first_annotation", "latest_annotation", "annotation_count"])

    return annotation


def change_object_label(profile: Profile, annotation: ObjectDetectionAnnotation, wikidata_id: str) -> None:
    if not is_object_annotation_editable(profile.id, annotation):
        raise AnnotationNotEditable

    annotation.detected_object = _get_label(wikidata_id)
    annotation.save()

    photo = annotation.photo
    if photo.first_annotation is None:
        photo.first_annotation = annotation.modified_on
    photo.latest_annotation = annotation.modified_on
    photo.light_save(update_fields=["first_annotation", "latest_annotation"])


def remove_object_annotation(annotation: ObjectDetectionAnnotation) -> None:
    annotation.deleted_on = date.today()
    annotation.save()

    photo = annotation.photo
    if photo.annotation_count > 0:
        photo.annotation_count -= 1
        if photo.annotation_count == 0:
            photo.latest_annotation = None
            photo.first_annotation = None
        photo.light_save(update_fields=["annotation_count", "first_annotation", "latest_annotation"])


def set_object_feedback(
    profile: Profile,
    annotation: ObjectDetectionAnnotation,
    is_correct: bool,
    alternative_wikidata_id: str | None,
) -> ObjectAnnotationFeedback:
    """Store the user's opinion of the object annotation, replacing their earlier one."""
    feedback = ObjectAnnotationFeedback.objects.filter(user=profile, object_detection_annotation=annotation).first()
    if feedback is None:
        feedback = ObjectAnnotationFeedback(user=profile, object_detection_annotation=annotation)

    feedback.confirmation = is_correct
    feedback.alternative_object = _get_label(alternative_wikidata_id) if alternative_wikidata_id else None
    feedback.save()

    return feedback


def remove_object_feedback(profile: Profile, annotation: ObjectDetectionAnnotation) -> None:
    ObjectAnnotationFeedback.objects.filter(user=profile, object_detection_annotation=annotation).delete()


def get_object_annotations(
    annotations: list[ObjectDetectionAnnotation], profile: Profile | None
) -> list[ObjectAnnotation]:
    if profile is None:
        return [ObjectAnnotation(annotation=annotation, viewer=None) for annotation in annotations]

    feedback = {
        item.object_detection_annotation_id: item
        for item in ObjectAnnotationFeedback.objects.filter(object_detection_annotation__in=annotations, user=profile)
        .order_by("object_detection_annotation_id", "-created_on")
        .distinct("object_detection_annotation_id")
        .select_related("alternative_object")
    }

    return [
        ObjectAnnotation(
            annotation=annotation,
            viewer=ObjectViewerState(
                can_edit=is_object_annotation_editable(profile.id, annotation),
                feedback=feedback.get(annotation.id),
            ),
        )
        for annotation in annotations
    ]


def get_photo_annotations(photo: Photo, profile: Profile | None) -> PhotoAnnotations:
    """Face and object annotations of a photo, and people linked to it without a marked face."""
    rectangles = list(
        FaceRecognitionRectangle.objects.filter(photo=photo, deleted__isnull=True)
        .select_related("subject_consensus", "subject_ai_suggestion", "user__user")
        .order_by("id")
    )
    objects = list(
        ObjectDetectionAnnotation.objects.filter(photo=photo, deleted_on__isnull=True)
        .select_related("detected_object", "user__user")
        .order_by("id")
    )

    people_with_face = {
        person_id
        for rectangle in rectangles
        for person_id in (rectangle.subject_consensus_id, rectangle.subject_ai_suggestion_id)
        if person_id is not None
    }
    people_without_face = [
        album_photo.album
        for album_photo in AlbumPhoto.objects.filter(photo=photo, album__atype=Album.PERSON)
        .exclude(album_id__in=people_with_face)
        .select_related("album")
        .order_by("album_id")
        .distinct("album_id")
    ]

    return PhotoAnnotations(
        faces=get_face_annotations(rectangles, profile),
        objects=get_object_annotations(objects, profile),
        people_without_face=people_without_face,
    )
