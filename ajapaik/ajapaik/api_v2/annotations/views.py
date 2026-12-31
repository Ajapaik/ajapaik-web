from collections.abc import Iterator
from contextlib import contextmanager

from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.annotations.serializers import (
    FaceAnnotationChangeSerializer,
    FaceAnnotationSerializer,
    FaceFeedbackRequestSerializer,
    NewFaceAnnotationSerializer,
    NewObjectAnnotationSerializer,
    ObjectAnnotationSerializer,
    ObjectFeedbackRequestSerializer,
    ObjectLabelRequestSerializer,
    PhotoAnnotationsSerializer,
    to_subject_data,
)
from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.exceptions import ExternalServiceUnavailable
from ajapaik.ajapaik.api_v2.permissions import IsRegisteredUserOrReadOnly
from ajapaik.ajapaik.decorators import _is_registered_user
from ajapaik.ajapaik.models import Photo, Profile
from ajapaik.ajapaik_face_recognition.models import FaceRecognitionRectangle
from ajapaik.ajapaik_face_recognition.services import (
    FaceBox,
    FaceFeedback,
    add_face_annotation,
    get_face_annotations,
    remove_face_annotation,
    set_face_feedback,
    update_face_annotation,
)
from ajapaik.ajapaik_object_recognition.models import ObjectDetectionAnnotation
from ajapaik.ajapaik_object_recognition.services import (
    AnnotationNotEditable,
    ObjectBox,
    UnknownWikidataItem,
    WikidataUnavailable,
    add_object_annotation,
    change_object_label,
    get_object_annotations,
    get_photo_annotations,
    remove_object_annotation,
    remove_object_feedback,
    set_object_feedback,
)


def _get_photo(photo_id: int) -> Photo:
    photo = Photo.objects.filter(pk=photo_id).first()
    if photo is None:
        raise NotFound
    return photo


def _viewer(request: Request) -> Profile | None:
    return request.user.profile if _is_registered_user(request.user) else None


def _get_face(annotation_id: int) -> FaceRecognitionRectangle:
    rectangle = (
        FaceRecognitionRectangle.objects.filter(pk=annotation_id, deleted__isnull=True)
        .select_related("photo", "subject_consensus", "subject_ai_suggestion", "user__user")
        .first()
    )
    if rectangle is None:
        raise NotFound
    return rectangle


def _get_object(annotation_id: int) -> ObjectDetectionAnnotation:
    annotation = (
        ObjectDetectionAnnotation.objects.filter(pk=annotation_id, deleted_on__isnull=True)
        .select_related("photo", "detected_object", "user__user")
        .first()
    )
    if annotation is None:
        raise NotFound
    return annotation


def _face_response(request: Request, annotation_id: int, status_code: int = status.HTTP_200_OK) -> Response:
    face = get_face_annotations([_get_face(annotation_id)], request.user.profile)[0]
    return Response(FaceAnnotationSerializer(face).data, status=status_code)


def _object_response(request: Request, annotation_id: int, status_code: int = status.HTTP_200_OK) -> Response:
    item = get_object_annotations([_get_object(annotation_id)], request.user.profile)[0]
    return Response(ObjectAnnotationSerializer(item).data, status=status_code)


@contextmanager
def _wikidata_errors(field: str) -> Iterator[None]:
    try:
        yield
    except UnknownWikidataItem as exc:
        raise ValidationError({field: [_("Wikidata has no item with this id.")]}) from exc
    except WikidataUnavailable as exc:
        raise ExternalServiceUnavailable(_("Wikidata is not available. Please try again later.")) from exc


class PhotoAnnotationsView(V2APIMixin, APIView):
    """Faces and objects marked on a photo, and people linked to it without a marked face."""

    permission_classes = [IsRegisteredUserOrReadOnly]

    @extend_schema(responses=PhotoAnnotationsSerializer)
    def get(self, request: Request, photo_id: int) -> Response:
        annotations = get_photo_annotations(_get_photo(photo_id), _viewer(request))
        return Response(PhotoAnnotationsSerializer(annotations).data)


class PhotoFaceAnnotationListView(V2APIMixin, APIView):
    """Mark a face on a photo, optionally with who it is and their age group and gender."""

    @extend_schema(request=NewFaceAnnotationSerializer, responses={201: FaceAnnotationSerializer})
    def post(self, request: Request, photo_id: int) -> Response:
        photo = _get_photo(photo_id)
        serializer = NewFaceAnnotationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        rectangle = add_face_annotation(
            request.user.profile,
            photo,
            FaceBox(**data["box"]),
            subject=data["subject_id"],
            subject_data=to_subject_data(data["subject_data"]),
        )
        return _face_response(request, rectangle.id, status.HTTP_201_CREATED)


class FaceAnnotationDetailView(V2APIMixin, APIView):
    """PATCH suggests who is on the face and/or their age group and gender; DELETE removes the face.

    Any registered user may remove a face, as in the legacy UI.
    """

    @extend_schema(request=FaceAnnotationChangeSerializer, responses=FaceAnnotationSerializer)
    def patch(self, request: Request, annotation_id: int) -> Response:
        rectangle = _get_face(annotation_id)
        serializer = FaceAnnotationChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        update_face_annotation(
            request.user.profile,
            rectangle,
            subject=data.get("subject_id"),
            subject_data=to_subject_data(data.get("subject_data")),
        )
        return _face_response(request, annotation_id)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request: Request, annotation_id: int) -> Response:
        remove_face_annotation(_get_face(annotation_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class FaceAnnotationFeedbackView(V2APIMixin, APIView):
    """The current user's opinion of a face: is it a face, and is the right person tagged."""

    @extend_schema(request=FaceFeedbackRequestSerializer, responses=FaceAnnotationSerializer)
    def put(self, request: Request, annotation_id: int) -> Response:
        rectangle = _get_face(annotation_id)
        serializer = FaceFeedbackRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        set_face_feedback(
            request.user.profile,
            rectangle,
            FaceFeedback(
                is_face=data["is_face"],
                is_correct_subject=data["is_correct_subject"],
                alternative_subject=data["alternative_subject_id"],
            ),
        )
        return _face_response(request, annotation_id)


class PhotoObjectAnnotationListView(V2APIMixin, APIView):
    """Mark an object on a photo with a Wikidata item as its label."""

    @extend_schema(request=NewObjectAnnotationSerializer, responses={201: ObjectAnnotationSerializer})
    def post(self, request: Request, photo_id: int) -> Response:
        photo = _get_photo(photo_id)
        serializer = NewObjectAnnotationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with _wikidata_errors("wikidata_id"):
            annotation = add_object_annotation(
                request.user.profile, photo, ObjectBox(**data["box"]), data["wikidata_id"]
            )
        return _object_response(request, annotation.id, status.HTTP_201_CREATED)


class ObjectAnnotationDetailView(V2APIMixin, APIView):
    """PATCH changes the label of the user's own object within 24 hours of adding it; DELETE removes the object.

    Any registered user may remove an object, as in the legacy UI.
    """

    @extend_schema(request=ObjectLabelRequestSerializer, responses=ObjectAnnotationSerializer)
    def patch(self, request: Request, annotation_id: int) -> Response:
        annotation = _get_object(annotation_id)
        serializer = ObjectLabelRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with _wikidata_errors("wikidata_id"):
                change_object_label(request.user.profile, annotation, serializer.validated_data["wikidata_id"])
        except AnnotationNotEditable as exc:
            raise PermissionDenied(
                _("You can only change the label of your own object within 24 hours of adding it.")
            ) from exc
        return _object_response(request, annotation_id)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request: Request, annotation_id: int) -> Response:
        remove_object_annotation(_get_object(annotation_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


class ObjectAnnotationFeedbackView(V2APIMixin, APIView):
    """The current user's opinion of an object label: PUT sets it, DELETE removes it."""

    @extend_schema(request=ObjectFeedbackRequestSerializer, responses=ObjectAnnotationSerializer)
    def put(self, request: Request, annotation_id: int) -> Response:
        annotation = _get_object(annotation_id)
        serializer = ObjectFeedbackRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        with _wikidata_errors("alternative_wikidata_id"):
            set_object_feedback(
                request.user.profile, annotation, data["is_correct"], data["alternative_wikidata_id"]
            )
        return _object_response(request, annotation_id)

    @extend_schema(request=None, responses=ObjectAnnotationSerializer)
    def delete(self, request: Request, annotation_id: int) -> Response:
        remove_object_feedback(request.user.profile, _get_object(annotation_id))
        return _object_response(request, annotation_id)
