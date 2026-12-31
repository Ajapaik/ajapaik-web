from ajapaik.ajapaik.models import Profile
from ajapaik.ajapaik_object_recognition.domain.object_annotation_update_request import (
    ObjectAnnotationUpdateRequest,
)
from ajapaik.ajapaik_object_recognition.models import ObjectDetectionAnnotation
from ajapaik.ajapaik_object_recognition.services import (
    AnnotationNotEditable,
    change_object_label,
)


def update_object_annotation(user_id: int, request: ObjectAnnotationUpdateRequest):
    if request.wikidata_label_id is None:
        raise Exception("Object ID must be provided")

    annotation = ObjectDetectionAnnotation.objects.get(pk=request.rectangle_id)

    try:
        change_object_label(
            Profile.objects.get(pk=user_id), annotation, request.wikidata_label_id
        )
    except AnnotationNotEditable:
        return False
