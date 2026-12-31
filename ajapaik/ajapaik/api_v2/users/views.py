from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.users.serializers import UserProfileSerializer
from ajapaik.ajapaik_profile.services import get_profile_summary


class UserProfileView(V2APIMixin, APIView):
    """A user's public profile: points and contributions."""

    permission_classes = [AllowAny]

    @extend_schema(responses=UserProfileSerializer)
    def get(self, request: Request, user_id: int) -> Response:
        summary = get_profile_summary(user_id)
        if summary is None:
            raise NotFound
        return Response(UserProfileSerializer(summary).data)
