from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from ajapaik.ajapaik.models import Photo

MAX_SELECTION_CHANGE = 10000


def _photo_ids_field(help_text: str) -> serializers.ListField:
    return serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        max_length=MAX_SELECTION_CHANGE,
        required=False,
        default=list,
        help_text=help_text,
    )


class PhotoSelectionSerializer(serializers.Serializer):
    """Serializes ``ajapaik.photo_selection_service.PhotoSelection``; shared with the legacy selection."""

    photo_ids = serializers.ListField(child=serializers.IntegerField(), read_only=True, help_text="Ascending.")
    updated_at = serializers.DateTimeField(allow_null=True, read_only=True)


class PhotoSelectionChangesSerializer(serializers.Serializer):
    add = _photo_ids_field("Photo ids to select.")
    remove = _photo_ids_field("Photo ids to unselect; applied after add.")

    def validate_add(self, photo_ids: list[int]) -> list[int]:
        unknown = set(photo_ids) - set(Photo.objects.filter(pk__in=photo_ids).values_list("pk", flat=True))
        if unknown:
            raise serializers.ValidationError(
                _("Unknown photo ids: %(ids)s") % {"ids": ", ".join(str(photo_id) for photo_id in sorted(unknown))}
            )
        return photo_ids

    def validate(self, attrs: dict) -> dict:
        if not attrs["add"] and not attrs["remove"]:
            raise serializers.ValidationError(_("Give add, remove or both."))
        return attrs
