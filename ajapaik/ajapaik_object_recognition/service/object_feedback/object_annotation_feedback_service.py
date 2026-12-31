from ajapaik.ajapaik.models import Profile
from ajapaik.ajapaik_object_recognition.domain.add_object_detection_feedback import (
    AddObjectDetectionFeedback,
)
from ajapaik.ajapaik_object_recognition.domain.remove_object_annotation_feedback import (
    RemoveObjectAnnotationFeedback,
)
from ajapaik.ajapaik_object_recognition.models import ObjectDetectionAnnotation
from ajapaik.ajapaik_object_recognition.services import (
    remove_object_feedback,
    set_object_feedback,
)


def add_feedback(request: AddObjectDetectionFeedback):
    set_object_feedback(
        Profile.objects.get(pk=request.user_id),
        ObjectDetectionAnnotation.objects.get(pk=request.object_annotation_id),
        request.is_confirmation,
        request.alternative_wikidata_label_id,
    )


def remove_feedback(remove_object_annotation_feedback: RemoveObjectAnnotationFeedback):
    remove_object_feedback(
        Profile.objects.get(pk=remove_object_annotation_feedback.user_id),
        ObjectDetectionAnnotation.objects.get(
            pk=remove_object_annotation_feedback.annotation_id
        ),
    )
