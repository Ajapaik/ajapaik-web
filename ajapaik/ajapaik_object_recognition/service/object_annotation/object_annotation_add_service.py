from django.http import HttpRequest

from ajapaik.ajapaik.models import Album, Photo
from ajapaik.ajapaik_face_recognition.services import (
    FaceBox,
    SubjectData,
    add_face_annotation,
)
from ajapaik.ajapaik_object_recognition.domain.add_detection_annotation import (
    AddDetectionAnnotation,
)
from ajapaik.ajapaik_object_recognition.object_annotation_utils import (
    AGE_NOT_SURE,
    GENDER_NOT_SURE,
)
from ajapaik.ajapaik_object_recognition.services import (
    ObjectBox,
    add_object_annotation,
)


def add_annotation(
    add_detection_annotation: AddDetectionAnnotation, request: HttpRequest
) -> None:
    wikidata_label_id = add_detection_annotation.wikidata_label_id
    subject_id = add_detection_annotation.subject_id
    profile = request.get_user().profile

    if wikidata_label_id is None and add_detection_annotation.is_saving_object:
        raise Exception("Object ID has to be provided for object annotation adding")

    photo = Photo.objects.get(pk=add_detection_annotation.photo_id)

    if wikidata_label_id is not None and len(wikidata_label_id) > 0:
        add_object_annotation(
            profile,
            photo,
            ObjectBox(
                x1=float(add_detection_annotation.x1),
                y1=float(add_detection_annotation.y1),
                x2=float(add_detection_annotation.x2),
                y2=float(add_detection_annotation.y2),
            ),
            wikidata_label_id,
        )
    else:
        add_face_annotation(
            profile,
            photo,
            FaceBox(
                x1=int(float(add_detection_annotation.x1)),
                y1=int(float(add_detection_annotation.y1)),
                x2=int(float(add_detection_annotation.x2)),
                y2=int(float(add_detection_annotation.y2)),
            ),
            subject=Album.objects.get(pk=subject_id)
            if subject_id is not None and subject_id > 0
            else None,
            subject_data=_get_subject_data(add_detection_annotation),
        )


def _get_subject_data(
    add_detection_annotation: AddDetectionAnnotation,
) -> SubjectData | None:
    gender = add_detection_annotation.gender
    age = add_detection_annotation.age_group
    gender = int(gender) if gender is not None else None
    age = int(age) if age is not None else None

    is_gender_sent = gender is not None and gender < GENDER_NOT_SURE
    is_age_sent = age is not None and age < AGE_NOT_SURE

    if is_gender_sent or is_age_sent:
        return SubjectData(age=age, gender=gender)

    return None
