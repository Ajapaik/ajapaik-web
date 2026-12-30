from dataclasses import dataclass

from allauth.account import app_settings as account_settings
from django.contrib.auth.models import AnonymousUser
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.auth.serializers import (
    LoginSerializer,
    PasswordResetSerializer,
    ProfileSettingsSerializer,
    RegistrationResultSerializer,
    RegistrationSerializer,
    SessionSerializer,
)
from ajapaik.ajapaik.api_v2.base import V2APIMixin, V2SessionAuthentication
from ajapaik.ajapaik_profile.services import (
    AccountFormInvalid,
    CurrentSession,
    EmailNotVerified,
    get_current_session,
    log_in,
    log_out,
    request_password_reset,
    sign_up,
    update_profile_settings,
)


@dataclass(frozen=True)
class RegistrationResult:
    email_verification_required: bool
    session: CurrentSession


def _validation_error(exc: AccountFormInvalid) -> ValidationError:
    errors = dict(exc.errors)
    if "__all__" in errors:
        errors[api_settings.NON_FIELD_ERRORS_KEY] = errors.pop("__all__")
    return ValidationError(errors)


# The CSRF cookie lets the frontend send the token back on its first write, e.g. a login.
@method_decorator([never_cache, ensure_csrf_cookie], name="dispatch")
class MeView(V2APIMixin, APIView):
    """The current visitor; ``user`` is null for anonymous visitors."""

    permission_classes = [AllowAny]

    @extend_schema(responses=SessionSerializer)
    def get(self, request: Request) -> Response:
        return Response(SessionSerializer(get_current_session(request.user)).data)


@method_decorator(never_cache, name="dispatch")
class MySettingsView(V2APIMixin, APIView):
    """Change the current user's settings. Returns the updated session, like ``/me/``."""

    @extend_schema(request=ProfileSettingsSerializer, responses=SessionSerializer)
    def patch(self, request: Request) -> Response:
        serializer = ProfileSettingsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        update_profile_settings(request.user.profile, serializer.validated_data)
        return Response(SessionSerializer(get_current_session(request.user)).data)


@method_decorator(never_cache, name="dispatch")
class AuthActionView(V2APIMixin, APIView):
    """Base for login, logout, registration and password reset.

    Open to anonymous visitors, but unlike other v2 writes they also require the CSRF token from
    anonymous visitors; otherwise another site could log a visitor into an account of its choosing.
    """

    permission_classes = [AllowAny]

    def initial(self, request: Request, *args: object, **kwargs: object) -> None:
        super().initial(request, *args, **kwargs)
        V2SessionAuthentication().enforce_csrf(request)


class LoginView(AuthActionView):
    """Log in with e-mail and password. Social logins use the allauth pages."""

    @extend_schema(request=LoginSerializer, responses=SessionSerializer)
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            user = log_in(request._request, serializer.validated_data)
        except AccountFormInvalid as exc:
            raise _validation_error(exc) from exc
        except EmailNotVerified as exc:
            raise ValidationError(
                {"email": [_("Please verify your e-mail address. We have sent you a verification link.")]},
                code="email_not_verified",
            ) from exc
        return Response(SessionSerializer(get_current_session(user)).data)


class LogoutView(AuthActionView):
    @extend_schema(request=None, responses=SessionSerializer)
    def post(self, request: Request) -> Response:
        log_out(request._request)
        return Response(SessionSerializer(get_current_session(AnonymousUser())).data)


class RegistrationView(AuthActionView):
    """Create an account. With mandatory e-mail verification the user is logged in after verifying."""

    @extend_schema(request=RegistrationSerializer, responses={201: RegistrationResultSerializer})
    def post(self, request: Request) -> Response:
        serializer = RegistrationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            sign_up(request._request, serializer.validated_data)
        except AccountFormInvalid as exc:
            raise _validation_error(exc) from exc
        result = RegistrationResult(
            email_verification_required=(
                account_settings.EMAIL_VERIFICATION
                == account_settings.EmailVerificationMethod.MANDATORY
            ),
            session=get_current_session(request._request.user),
        )
        return Response(RegistrationResultSerializer(result).data, status=status.HTTP_201_CREATED)


class PasswordResetView(AuthActionView):
    """Send a password reset e-mail. Always succeeds for a valid address, so it does not reveal accounts."""

    @extend_schema(request=PasswordResetSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        request_password_reset(request._request, serializer.validated_data["email"])
        return Response(status=status.HTTP_204_NO_CONTENT)
