from django.contrib.auth.models import AbstractBaseUser, AnonymousUser
from django.core.exceptions import ImproperlyConfigured
from rest_framework.exceptions import NotAuthenticated
from rest_framework.permissions import SAFE_METHODS, BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from ajapaik.ajapaik.decorators import _is_registered_user

CSV_UPLOADERS_GROUP = "csv_uploaders"


def is_in_group(user: AbstractBaseUser | AnonymousUser, group_name: str) -> bool:
    return user.groups.filter(name=group_name).exists()


class IsRegisteredUser(BasePermission):
    """Active, non-anonymous user; same rule as the legacy ``registered_*`` decorators.

    Legacy pseudo users are logged in but not registered; they get 401 like anonymous visitors.
    """

    def has_permission(self, request: Request, view: APIView) -> bool:
        if not _is_registered_user(request.user):
            raise NotAuthenticated
        return True


class IsRegisteredUserOrReadOnly(IsRegisteredUser):
    """Anyone may read; only registered users may write."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        return request.method in SAFE_METHODS or super().has_permission(request, view)


class IsInGroup(IsRegisteredUser):
    """Registered user who belongs to ``group_name``.

    Reuse by subclassing and setting ``group_name``.
    """

    group_name: str = ""

    def has_permission(self, request: Request, view: APIView) -> bool:
        if not self.group_name:
            raise ImproperlyConfigured(f"{type(self).__name__} must define group_name")
        return super().has_permission(request, view) and is_in_group(request.user, self.group_name)


class IsCsvUploader(IsInGroup):
    group_name = CSV_UPLOADERS_GROUP
