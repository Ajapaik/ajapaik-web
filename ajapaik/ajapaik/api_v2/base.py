import logging
from collections.abc import Callable
from typing import Any

from django.http import HttpRequest, JsonResponse
from django.utils.translation import gettext as _
from rest_framework import status
from rest_framework.authentication import BaseAuthentication, SessionAuthentication
from rest_framework.permissions import BasePermission
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import exception_handler, set_rollback

from ajapaik.ajapaik.api_v2.permissions import IsRegisteredUser

# Same logger Django uses for unhandled view errors, so admin e-mails and Sentry still receive them.
request_logger = logging.getLogger("django.request")


def v2_exception_handler(exc: Exception, context: dict[str, Any]) -> Response:
    """DRF's standard error format, plus a JSON body for unexpected errors instead of Django's HTML page."""
    response = exception_handler(exc, context)
    if response is not None:
        return response

    set_rollback()
    request = context.get("request")
    django_request = getattr(request, "_request", None)
    request_logger.error(
        "Internal Server Error: %s",
        getattr(django_request, "path", ""),
        exc_info=exc,
        extra={"status_code": status.HTTP_500_INTERNAL_SERVER_ERROR, "request": django_request},
    )
    return Response(
        {"detail": _("Internal server error.")},
        status=status.HTTP_500_INTERNAL_SERVER_ERROR,
    )


def v2_not_found(request: HttpRequest, *args: Any, **kwargs: Any) -> JsonResponse:
    """JSON 404 for any /api/v2/ path that does not match an endpoint."""
    return JsonResponse({"detail": _("Not found.")}, status=status.HTTP_404_NOT_FOUND)


class V2SessionAuthentication(SessionAuthentication):
    """Session authentication that answers 401 instead of 403 when the user is not logged in.

    DRF only uses 401 when the authentication class provides a ``WWW-Authenticate`` value.
    Clients can then tell "log in first" (401) apart from "not allowed" or a CSRF failure (403).
    """

    def authenticate_header(self, request: Request) -> str:
        return "Session"


class V2APIMixin:
    """Shared configuration for every /api/v2/ view.

    - Session authentication with CSRF enforced (unlike the CSRF-exempt v1 API).
    - Registered users only unless a view overrides ``permission_classes``.
    - 401 when the user must log in, 403 when a logged-in user is not allowed.
    - JSON responses only, including errors; no HTML browsable API.
    - DRF's standard error format, without the v1 ``"error": 7`` field.
    """

    authentication_classes: list[type[BaseAuthentication]] = [V2SessionAuthentication]
    permission_classes: list[type[BasePermission]] = [IsRegisteredUser]
    renderer_classes: list[type[BaseRenderer]] = [JSONRenderer]

    def get_exception_handler(self) -> Callable[[Exception, dict[str, Any]], Response]:
        return v2_exception_handler
