from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.leaderboard.serializers import (
    AlbumLeaderboardSerializer,
    LeaderboardLimitSerializer,
    LeaderboardQuerySerializer,
    LeaderboardSerializer,
)
from ajapaik.ajapaik.decorators import _is_registered_user
from ajapaik.ajapaik.models import Album, Profile
from ajapaik.ajapaik_leaderboard.services import get_album_leaderboard, get_general_leaderboard


def _viewer(request: Request) -> Profile | None:
    return request.user.profile if _is_registered_user(request.user) else None


class LeaderboardView(V2APIMixin, APIView):
    """Top users by recent activity or all-time score."""

    permission_classes = [AllowAny]

    @extend_schema(parameters=[LeaderboardQuerySerializer], responses=LeaderboardSerializer)
    def get(self, request: Request) -> Response:
        serializer = LeaderboardQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        leaderboard = get_general_leaderboard(
            serializer.validated_data["period"], _viewer(request), serializer.validated_data["limit"]
        )
        return Response(LeaderboardSerializer(leaderboard).data)


class AlbumLeaderboardView(V2APIMixin, APIView):
    """Top users by points for a public album's photos, including subalbums and rephotos."""

    permission_classes = [AllowAny]

    @extend_schema(parameters=[LeaderboardLimitSerializer], responses=AlbumLeaderboardSerializer)
    def get(self, request: Request, album_id: int) -> Response:
        album = Album.objects.filter(pk=album_id, is_public=True).first()
        if album is None:
            raise NotFound
        serializer = LeaderboardLimitSerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        leaderboard = get_album_leaderboard(album, _viewer(request), serializer.validated_data["limit"])
        return Response(AlbumLeaderboardSerializer(leaderboard).data)
