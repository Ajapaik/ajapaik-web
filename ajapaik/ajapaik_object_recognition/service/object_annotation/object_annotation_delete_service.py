from ajapaik.ajapaik_object_recognition.domain.annotation_remove_request import (
    AnnotationRemove,
)
from ajapaik.ajapaik_object_recognition.models import ObjectDetectionAnnotation
from ajapaik.ajapaik_object_recognition.services import remove_object_annotation


def remove_annotation(annotation_remove_request: AnnotationRemove) -> bool:
    remove_object_annotation(
        ObjectDetectionAnnotation.objects.get(pk=annotation_remove_request.annotation_id)
    )
    return True
