from django.conf import settings
from rest_framework import serializers
from rest_framework_dataclasses.serializers import DataclassSerializer

from ajapaik.ajapaik.api_v2.permissions import CSV_UPLOADERS_GROUP, is_in_group
from ajapaik.ajapaik.models import Profile
from ajapaik.ajapaik_profile.services import Credentials, NewAccount, ProfileSettingsChanges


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


class LoginSerializer(DataclassSerializer):
    class Meta:
        dataclass = Credentials
        extra_kwargs = {"email": {"max_length": 254}, "password": {"trim_whitespace": False}}


class RegistrationSerializer(DataclassSerializer):
    class Meta:
        dataclass = NewAccount
        extra_kwargs = {
            "email": {"max_length": 254},
            "first_name": {"max_length": 30},
            "last_name": {"max_length": 30},
            "password": {"trim_whitespace": False},
            "captcha": {"required": False, "allow_blank": True},
        }


class RegistrationResultSerializer(serializers.Serializer):
    email_verification_required = serializers.BooleanField(read_only=True)
    session = SessionSerializer(read_only=True)


class PasswordResetSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class ProfileSettingsSerializer(DataclassSerializer):
    """Partial update: omitted settings are left unchanged; null is not accepted."""

    display_name = serializers.CharField(max_length=255, required=False)
    preferred_language = serializers.ChoiceField(
        choices=[code for code, _name in settings.LANGUAGES], required=False
    )
    newsletter_consent = serializers.BooleanField(required=False)
    wikimedia_commons_rephoto_upload_consent = serializers.BooleanField(required=False)

    class Meta:
        dataclass = ProfileSettingsChanges
