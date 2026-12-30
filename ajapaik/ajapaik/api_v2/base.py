from collections.abc import Callable
from typing import Any

from rest_framework.authentication import BaseAuthentication, SessionAuthentication
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import exception_handler

from ajapaik.ajapaik.api_v2.permissions import IsRegisteredUser


class V2APIMixin:
    """Shared configuration for every /api/v2/ view.

    - Session authentication with CSRF enforced (unlike the CSRF-exempt v1 API).
    - Registered users only unless a view overrides ``permission_classes``.
    - DRF's standard error format, without the v1 ``"error": 7`` field.
    """

    authentication_classes: list[type[BaseAuthentication]] = [SessionAuthentication]
    permission_classes: list[type[BasePermission]] = [IsRegisteredUser]

    def get_exception_handler(self) -> Callable[[Exception, dict[str, Any]], Response | None]:
        return exception_handler
