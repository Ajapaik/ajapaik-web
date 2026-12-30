from rest_framework import serializers

from ajapaik.ajapaik.api_v2.permissions import CSV_UPLOADERS_GROUP, is_in_group
from ajapaik.ajapaik.models import Profile


class CurrentUserPermissionsSerializer(serializers.Serializer):
    is_staff = serializers.BooleanField(source="user.is_staff", read_only=True)
    is_superuser = serializers.BooleanField(source="user.is_superuser", read_only=True)
    can_import_csv = serializers.SerializerMethodField()

    def get_can_import_csv(self, profile: Profile) -> bool:
        return is_in_group(profile.user, CSV_UPLOADERS_GROUP)


class CurrentUserSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = Profile
        fields = [
            "preferred_language",
            "newsletter_consent",
            "wikimedia_commons_rephoto_upload_consent",
        ]
        read_only_fields = fields


class CurrentUserSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="user_id", read_only=True)
    display_name = serializers.CharField(source="get_display_name", read_only=True)
    profile_url = serializers.CharField(source="get_profile_url", read_only=True)
    permissions = CurrentUserPermissionsSerializer(source="*", read_only=True)
    settings = CurrentUserSettingsSerializer(source="*", read_only=True)

    class Meta:
        model = Profile
        fields = ["id", "display_name", "profile_url", "permissions", "settings"]


class SessionSerializer(serializers.Serializer):
    """Serializes ``ajapaik_profile.services.CurrentSession``."""

    is_authenticated = serializers.BooleanField(read_only=True)
    language = serializers.CharField(read_only=True)
    user = CurrentUserSerializer(source="profile", read_only=True, allow_null=True)
