from ajapaik.ajapaik_face_recognition.domain.face_annotation_remove_request import (
    FaceAnnotationRemoveRequest,
)
from ajapaik.ajapaik_face_recognition.models import FaceRecognitionRectangle
from ajapaik.ajapaik_face_recognition.services import remove_face_annotation


def remove_annotation(annotation_remove_request: FaceAnnotationRemoveRequest) -> bool:
    remove_face_annotation(
        FaceRecognitionRectangle.objects.get(pk=annotation_remove_request.annotation_id)
    )
    return True
