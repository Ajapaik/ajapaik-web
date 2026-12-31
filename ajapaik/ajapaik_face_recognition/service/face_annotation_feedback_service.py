from django.http import HttpRequest

from ajapaik.ajapaik.models import Album, Profile
from ajapaik.ajapaik_face_recognition.api import AddSubjectData
from ajapaik.ajapaik_face_recognition.domain.add_additional_subject_data import (
    AddAdditionalSubjectData,
)
from ajapaik.ajapaik_face_recognition.domain.face_annotation_feedback_request import (
    FaceAnnotationFeedbackRequest,
)
from ajapaik.ajapaik_face_recognition.models import FaceRecognitionRectangle
from ajapaik.ajapaik_face_recognition.service.face_annotation_edit_service import (
    get_existing_user_additional_data_suggestion,
)
from ajapaik.ajapaik_face_recognition.services import FaceFeedback, set_face_feedback


def add_feedback(request: FaceAnnotationFeedbackRequest, http_request: HttpRequest):
    face_annotation = FaceRecognitionRectangle.objects.get(pk=request.annotation_id)
    user = Profile.objects.get(pk=request.user_id)

    # TODO: Some kind of review process to delete rectangles not liked by N people?
    alternative_subject = (
        Album.objects.get(pk=request.alternative_subject_id)
        if request.alternative_subject_id is not None
        and request.alternative_subject_id > 0
        else None
    )
    set_face_feedback(
        user,
        face_annotation,
        FaceFeedback(
            is_face=request.is_confirmation,
            is_correct_subject=request.is_correct_name,
            alternative_subject=alternative_subject,
        ),
    )

    if not request.is_correct_age or not request.is_correct_gender:
        add_gender_and_age_feedback(user, face_annotation, request, http_request)


def add_gender_and_age_feedback(
    user: Profile,
    face_annotation: FaceRecognitionRectangle,
    request: FaceAnnotationFeedbackRequest,
    http_request: HttpRequest,
):
    existing_additional_data_suggestion = get_existing_user_additional_data_suggestion(
        user, face_annotation.id
    )

    age = None if request.is_correct_age else request.alternative_age
    gender = None if request.is_correct_gender else request.alternative_gender

    if existing_additional_data_suggestion is None:
        add_additional_subject_data = AddAdditionalSubjectData(
            subject_rectangle_id=face_annotation.id, age=age, gender=gender
        )
        AddSubjectData.add_subject_data(add_additional_subject_data, http_request)
    else:
        existing_additional_data_suggestion.age = age
        existing_additional_data_suggestion.gender = gender
        existing_additional_data_suggestion.save()
