import json

from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ajapaik.ajapaik.api_v2.photos.serializers import PersonSerializer, ProfileLinkSerializer
from ajapaik.ajapaik.models import Album
from ajapaik.ajapaik_curator.curator_drivers.wikidata import get_item_url
from ajapaik.ajapaik_face_recognition.constants import AgeGroup, Gender
from ajapaik.ajapaik_face_recognition.models import FaceRecognitionRectangle
from ajapaik.ajapaik_face_recognition.services import FaceAnnotation, SubjectData, get_face_box
from ajapaik.ajapaik_object_recognition.models import ObjectAnnotationClass
from ajapaik.ajapaik_object_recognition.services import ObjectAnnotation

AGES = {age.value: age.name.lower() for age in AgeGroup}
GENDERS = {gender.value: gender.name.lower() for gender in Gender}
FACE_ORIGINS = {
    FaceRecognitionRectangle.USER: "user",
    FaceRecognitionRectangle.ALGORITHM: "algorithm",
    FaceRecognitionRectangle.PICASA: "picasa",
}
AGE_CHOICES = list(AGES.values())
GENDER_CHOICES = list(GENDERS.values())
FACE_ORIGIN_CHOICES = list(FACE_ORIGINS.values())
OBJECT_ORIGIN_CHOICES = ["user", "algorithm"]
SUBJECT_SOURCE_CHOICES = ["consensus", "ai_suggestion"]

WIKIDATA_ID_PATTERN = r"^Q[1-9][0-9]*$"


def _key_for(values: dict[int, str], name: str | None) -> int | None:
    if name is None:
        return None
    return next(key for key, value in values.items() if value == name)


def get_label_name(label: ObjectAnnotationClass) -> str | None:
    """The label in the active language, falling back to English and then any language."""
    try:
        names = json.loads(label.translations)
    except ValueError:
        return label.translations or None
    if not isinstance(names, dict):
        return None
    language = (get_language() or "en")[:2]
    return names.get(language) or names.get("en") or next((name for name in names.values() if name), None)


class FaceBoxSerializer(serializers.Serializer):
    """Pixels of the original image; (x1, y1) is the top left corner."""

    x1 = serializers.IntegerField(min_value=0)
    y1 = serializers.IntegerField(min_value=0)
    x2 = serializers.IntegerField(min_value=0)
    y2 = serializers.IntegerField(min_value=0)

    def validate(self, attrs: dict) -> dict:
        if attrs["x2"] <= attrs["x1"] or attrs["y2"] <= attrs["y1"]:
            raise serializers.ValidationError(_("x2 and y2 must be greater than x1 and y1."))
        return attrs


class ObjectBoxSerializer(FaceBoxSerializer):
    """Pixels of the original image; (x1, y1) is the top left corner."""

    x1 = serializers.FloatField(min_value=0)
    y1 = serializers.FloatField(min_value=0)
    x2 = serializers.FloatField(min_value=0)
    y2 = serializers.FloatField(min_value=0)


class SubjectDataSerializer(serializers.Serializer):
    """Age group and gender of the depicted person; null when not given."""

    age = serializers.ChoiceField(choices=AGE_CHOICES, allow_null=True)
    gender = serializers.ChoiceField(choices=GENDER_CHOICES, allow_null=True)

    def to_representation(self, instance: object) -> dict:
        return {
            "age": AGES.get(getattr(instance, "age", None)),
            "gender": GENDERS.get(getattr(instance, "gender", None)),
        }


def to_subject_data(data: dict | None) -> SubjectData | None:
    if data is None:
        return None
    return SubjectData(age=_key_for(AGES, data["age"]), gender=_key_for(GENDERS, data["gender"]))


class FaceSubjectSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    source = serializers.ChoiceField(
        choices=SUBJECT_SOURCE_CHOICES,
        read_only=True,
        help_text="consensus when chosen by users, ai_suggestion when only suggested by face recognition.",
    )


class FaceFeedbackSerializer(serializers.Serializer):
    is_face = serializers.BooleanField(source="is_correct", read_only=True)
    is_correct_subject = serializers.BooleanField(source="is_correct_person", allow_null=True, read_only=True)
    alternative_subject = PersonSerializer(allow_null=True, read_only=True)


class FaceViewerSerializer(serializers.Serializer):
    """The current user's latest contributions."""

    subject = PersonSerializer(allow_null=True, read_only=True)
    subject_data = SubjectDataSerializer(allow_null=True, read_only=True)
    feedback = FaceFeedbackSerializer(allow_null=True, read_only=True)


class FaceAnnotationSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="rectangle.id", read_only=True)
    created_at = serializers.DateTimeField(source="rectangle.created", read_only=True)
    origin = serializers.SerializerMethodField()
    author = ProfileLinkSerializer(
        source="rectangle.user", allow_null=True, read_only=True, help_text="Null when detected automatically."
    )
    box = serializers.SerializerMethodField()
    subject = serializers.SerializerMethodField()
    subject_data = SubjectDataSerializer(source="rectangle", read_only=True)
    viewer = FaceViewerSerializer(allow_null=True, read_only=True, help_text="Null when not logged in.")

    @extend_schema_field(serializers.ChoiceField(choices=FACE_ORIGIN_CHOICES))
    def get_origin(self, face: FaceAnnotation) -> str:
        return FACE_ORIGINS[face.rectangle.origin]

    @extend_schema_field(FaceBoxSerializer)
    def get_box(self, face: FaceAnnotation) -> dict:
        box = get_face_box(face.rectangle)
        return {"x1": box.x1, "y1": box.y1, "x2": box.x2, "y2": box.y2}

    @extend_schema_field(FaceSubjectSerializer(allow_null=True))
    def get_subject(self, face: FaceAnnotation) -> dict | None:
        rectangle = face.rectangle
        if rectangle.subject_consensus is not None:
            person, source = rectangle.subject_consensus, "consensus"
        elif rectangle.subject_ai_suggestion is not None:
            person, source = rectangle.subject_ai_suggestion, "ai_suggestion"
        else:
            return None
        return {"id": person.id, "name": person.name, "source": source}


class ObjectLabelSerializer(serializers.Serializer):
    wikidata_id = serializers.CharField(read_only=True)
    name = serializers.SerializerMethodField(help_text="In the active language when available.")
    url = serializers.SerializerMethodField(help_text="The item page in the configured Wikidata instance.")

    def get_name(self, label: ObjectAnnotationClass) -> str | None:
        return get_label_name(label)

    def get_url(self, label: ObjectAnnotationClass) -> str:
        return get_item_url(label.wikidata_id)


class ObjectFeedbackSerializer(serializers.Serializer):
    is_correct = serializers.BooleanField(source="confirmation", read_only=True)
    alternative_label = ObjectLabelSerializer(source="alternative_object", allow_null=True, read_only=True)


class ObjectViewerSerializer(serializers.Serializer):
    can_edit = serializers.BooleanField(
        read_only=True, help_text="The user added it less than 24 hours ago and may change its label."
    )
    feedback = ObjectFeedbackSerializer(allow_null=True, read_only=True)


class ObjectAnnotationSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="annotation.id", read_only=True)
    created_at = serializers.DateTimeField(source="annotation.created_on", read_only=True)
    origin = serializers.SerializerMethodField()
    author = ProfileLinkSerializer(source="annotation.user", read_only=True)
    box = ObjectBoxSerializer(source="annotation", read_only=True)
    label = ObjectLabelSerializer(source="annotation.detected_object", read_only=True)
    viewer = ObjectViewerSerializer(allow_null=True, read_only=True, help_text="Null when not logged in.")

    @extend_schema_field(serializers.ChoiceField(choices=OBJECT_ORIGIN_CHOICES))
    def get_origin(self, item: ObjectAnnotation) -> str:
        return "user" if item.annotation.is_manual_detection else "algorithm"


class PhotoAnnotationsSerializer(serializers.Serializer):
    faces = FaceAnnotationSerializer(many=True, read_only=True)
    objects = ObjectAnnotationSerializer(many=True, read_only=True)
    people_without_face = PersonSerializer(
        many=True, read_only=True, help_text="People linked to the photo without a marked face."
    )


def _person_field(**kwargs: object) -> serializers.PrimaryKeyRelatedField:
    return serializers.PrimaryKeyRelatedField(queryset=Album.objects.filter(atype=Album.PERSON), **kwargs)


class NewFaceAnnotationSerializer(serializers.Serializer):
    box = FaceBoxSerializer()
    subject_id = _person_field(required=False, allow_null=True, default=None, help_text="Id of the person album.")
    subject_data = SubjectDataSerializer(required=False, allow_null=True, default=None)


class FaceAnnotationChangeSerializer(serializers.Serializer):
    """Suggest who is depicted, their age group and gender, or both."""

    subject_id = _person_field(required=False, help_text="Id of the person album.")
    subject_data = SubjectDataSerializer(required=False)

    def validate(self, attrs: dict) -> dict:
        if not attrs:
            raise serializers.ValidationError(_("Give subject_id, subject_data or both."))
        return attrs


class FaceFeedbackRequestSerializer(serializers.Serializer):
    is_face = serializers.BooleanField(help_text="The box marks a face.")
    is_correct_subject = serializers.BooleanField(required=False, allow_null=True, default=None)
    alternative_subject_id = _person_field(
        required=False, allow_null=True, default=None, help_text="Id of the person album the user thinks it is."
    )


class ObjectLabelRequestSerializer(serializers.Serializer):
    wikidata_id = serializers.RegexField(WIKIDATA_ID_PATTERN, help_text='A Wikidata item id, e.g. "Q726".')


class NewObjectAnnotationSerializer(ObjectLabelRequestSerializer):
    box = ObjectBoxSerializer()


class ObjectFeedbackRequestSerializer(serializers.Serializer):
    is_correct = serializers.BooleanField()
    alternative_wikidata_id = serializers.RegexField(
        WIKIDATA_ID_PATTERN, required=False, allow_null=True, default=None
    )
