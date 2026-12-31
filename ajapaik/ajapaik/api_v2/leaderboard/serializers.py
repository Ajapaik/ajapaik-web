from rest_framework import serializers

from ajapaik.ajapaik.api_v2.photos.serializers import AlbumLinkSerializer, ProfileLinkSerializer
from ajapaik.ajapaik_leaderboard.services import LEADERBOARD_MAX_LIMIT, LEADERBOARD_PERIODS


class LeaderboardLimitSerializer(serializers.Serializer):
    limit = serializers.IntegerField(
        min_value=1, max_value=LEADERBOARD_MAX_LIMIT, required=False, default=LEADERBOARD_MAX_LIMIT
    )


class LeaderboardQuerySerializer(LeaderboardLimitSerializer):
    period = serializers.ChoiceField(
        choices=list(LEADERBOARD_PERIODS),
        required=False,
        default="recent",
        help_text="recent: points from the latest actions of all users; all_time: total points.",
    )


class LeaderboardEntrySerializer(serializers.Serializer):
    position = serializers.IntegerField(read_only=True)
    score = serializers.IntegerField(read_only=True)
    user = ProfileLinkSerializer(source="profile", read_only=True)


class LeaderboardPositionSerializer(serializers.Serializer):
    position = serializers.IntegerField(read_only=True)
    score = serializers.IntegerField(read_only=True)


class LeaderboardSerializer(serializers.Serializer):
    """Top users. ``me`` is the current user's position, null for anonymous visitors."""

    results = LeaderboardEntrySerializer(source="entries", many=True, read_only=True)
    me = LeaderboardPositionSerializer(allow_null=True, read_only=True)


class AlbumLeaderboardSerializer(LeaderboardSerializer):
    album = AlbumLinkSerializer(read_only=True)
