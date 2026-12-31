from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from ajapaik.ajapaik.models import Album
from ajapaik.ajapaik_face_recognition.services import NewPerson

PERSON_GENDERS = {Album.FEMALE: "female", Album.MALE: "male"}
PERSON_GENDER_CHOICES = list(PERSON_GENDERS.values())


def _key_for(values: dict[int, str], name: str | None) -> int | None:
    if name is None:
        return None
    return next(key for key, value in values.items() if value == name)


class PersonSearchQuerySerializer(serializers.Serializer):
    search = serializers.CharField(
        required=False, default="", help_text="Part of the name in any language; all people when empty."
    )


class PersonDetailSerializer(serializers.ModelSerializer):
    gender = serializers.SerializerMethodField()
    photo_count = serializers.IntegerField(source="photo_count_with_subalbums", read_only=True)

    class Meta:
        model = Album
        fields = ["id", "name", "date_of_birth", "gender", "is_public_figure", "description", "photo_count"]

    @extend_schema_field(serializers.ChoiceField(choices=PERSON_GENDER_CHOICES, allow_null=True))
    def get_gender(self, person: Album) -> str | None:
        return PERSON_GENDERS.get(person.gender)


class NewPersonSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    date_of_birth = serializers.DateField(required=False, allow_null=True, default=None)
    gender = serializers.ChoiceField(choices=PERSON_GENDER_CHOICES, required=False, allow_null=True, default=None)
    is_public_figure = serializers.BooleanField(default=False)
    description = serializers.CharField(
        max_length=2047,
        required=False,
        allow_null=True,
        allow_blank=True,
        default=None,
        help_text="Other names and remarks that help tell people apart.",
    )

    def to_new_person(self) -> NewPerson:
        data = self.validated_data
        return NewPerson(
            name=data["name"],
            date_of_birth=data["date_of_birth"],
            gender=_key_for(PERSON_GENDERS, data["gender"]),
            is_public_figure=data["is_public_figure"],
            description=data["description"] or None,
        )
