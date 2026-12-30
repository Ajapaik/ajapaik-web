from django.core.exceptions import ImproperlyConfigured
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from ajapaik.ajapaik.decorators import _is_registered_user

CSV_UPLOADERS_GROUP = "csv_uploaders"


class IsRegisteredUser(BasePermission):
    """Active, non-anonymous user; same rule as the legacy ``registered_*`` decorators."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return _is_registered_user(request.user)


class IsInGroup(IsRegisteredUser):
    """Registered user who belongs to ``group_name``.

    Reuse by subclassing and setting ``group_name``.
    """

    group_name: str = ""

    def has_permission(self, request: Request, view: APIView) -> bool:
        if not self.group_name:
            raise ImproperlyConfigured(f"{type(self).__name__} must define group_name")
        return (
            super().has_permission(request, view)
            and request.user.groups.filter(name=self.group_name).exists()
        )


class IsCsvUploader(IsInGroup):
    group_name = CSV_UPLOADERS_GROUP
