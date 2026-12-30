from typing import Any

from django.utils.translation import gettext as _
from rest_framework import serializers
from rest_framework_dataclasses.serializers import DataclassSerializer

from ajapaik.ajapaik.models import Dating
from ajapaik.ajapaik_datings.services import NewDating

ACCURACY_VALUES = frozenset(value for value, _label in Dating.ACCURACY_CHOICES)


class NewDatingSerializer(DataclassSerializer):
    class Meta:
        dataclass = NewDating
        extra_kwargs = {
            "raw": {"max_length": 25, "allow_blank": True},
            "comment": {"allow_blank": True},
        }

    def _validate_accuracy(self, value: int | None) -> int | None:
        if value is not None and value not in ACCURACY_VALUES:
            raise serializers.ValidationError(_("Invalid accuracy."))
        return value

    def validate_start_accuracy(self, value: int | None) -> int | None:
        return self._validate_accuracy(value)

    def validate_end_accuracy(self, value: int | None) -> int | None:
        return self._validate_accuracy(value)

    def validate(self, attrs: Any) -> Any:
        new_dating = super().validate(attrs)
        if new_dating.start is None and new_dating.end is None:
            raise serializers.ValidationError(_("Enter a start or end date."))
        return new_dating


class PhotoDatingSerializer(serializers.ModelSerializer):
    full_name = serializers.CharField(
        source="profile.get_display_name", read_only=True, allow_null=True
    )
    confirmation_count = serializers.IntegerField(source="confirmations.count", read_only=True)
    this_user_has_confirmed = serializers.BooleanField(read_only=True)

    class Meta:
        model = Dating
        fields = [
            "id",
            "profile_id",
            "full_name",
            "raw",
            "comment",
            "start",
            "start_approximate",
            "start_accuracy",
            "end",
            "end_approximate",
            "end_accuracy",
            "created",
            "confirmation_count",
            "this_user_has_confirmed",
        ]
        read_only_fields = fields
