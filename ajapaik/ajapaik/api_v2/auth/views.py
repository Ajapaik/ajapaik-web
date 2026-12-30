from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.auth.serializers import SessionSerializer
from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik_profile.services import get_current_session


# The CSRF cookie lets the frontend send the token back on its first write, e.g. a login.
@method_decorator([never_cache, ensure_csrf_cookie], name="dispatch")
class MeView(V2APIMixin, APIView):
    """The current visitor; ``user`` is null for anonymous visitors."""

    permission_classes = [AllowAny]

    @extend_schema(responses=SessionSerializer)
    def get(self, request: Request) -> Response:
        return Response(SessionSerializer(get_current_session(request.user)).data)
