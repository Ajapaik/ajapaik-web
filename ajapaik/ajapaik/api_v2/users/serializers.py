from rest_framework import serializers
from rest_framework_dataclasses.serializers import DataclassSerializer

from ajapaik.ajapaik.api_v2.photos.serializers import ProfileLinkSerializer
from ajapaik.ajapaik.models import Profile
from ajapaik.ajapaik_profile.services import ProfileContributions, ProfileSummary


class ProfileContributionsSerializer(DataclassSerializer):
    action_count = serializers.IntegerField(read_only=True, help_text="All contributions; a rephoto counts twice.")

    class Meta:
        dataclass = ProfileContributions


class UserProfileSerializer(serializers.Serializer):
    """Serializes ``ajapaik.ajapaik_profile.services.ProfileSummary``.

    ``user.id`` differs from the requested id when the requested profile was merged into another one.
    """

    user = ProfileLinkSerializer(source="profile", read_only=True)
    picture_url = serializers.SerializerMethodField()
    points = serializers.IntegerField(read_only=True)
    contributions = ProfileContributionsSerializer(read_only=True)

    def get_picture_url(self, summary: ProfileSummary) -> str | None:
        profile: Profile = summary.profile
        if profile.fb_id:
            return f"https://graph.facebook.com/v7.0/{profile.fb_id}/picture?type=large"
        return profile.google_plus_picture or None
