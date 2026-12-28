from functools import wraps

from django.conf import settings
from django.contrib.auth.decorators import user_passes_test
from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse
from django.utils.translation import gettext as _

try:
    # Optional import: only used to detect that the user has linked a social account
    from allauth.socialaccount.models import SocialAccount  # type: ignore
except Exception:  # pragma: no cover - allauth always installed in this project
    SocialAccount = None  # type: ignore


def _is_registered_user(user):
    """Return True only for active, authenticated, non-anonymous users.

    Legacy ``AuthBackend`` previously auto-created pseudo users for anonymous
    sessions and bots with usernames starting with an underscore (e.g.,
    ``_<session>_<rand>`` or ``_bot_*``), and ``user_middleware`` now uses a
    shared inactive read-only account (``_ajapaik_anonymous_readonly``) for
    unauthenticated legacy views.

    Consider the user registered when:
    - user is authenticated AND active AND (is_staff, is_superuser, or has an email), OR
    - user is authenticated AND active AND username does not start with '_', OR
    - user is authenticated AND active AND has any linked SocialAccount
      (defensive: in case a real historical user has a username starting with '_').
    """
    if not user or not getattr(user, "is_authenticated", False):
        return False

    if not getattr(user, "is_active", False):
        return False

    if (
        getattr(user, "is_staff", False)
        or getattr(user, "is_superuser", False)
        or getattr(user, "email", "")
    ):
        return True

    username = getattr(user, "username", "") or ""
    if username and not username.startswith("_"):
        return True

    # Fallback: treat users with a social account as registered even if
    # the username happens to start with an underscore for historical reasons.
    if SocialAccount is not None:
        try:
            return SocialAccount.objects.filter(
                user_id=getattr(user, "id", None)
            ).exists()
        except Exception:
            # If DB is temporarily sluggish, do not kick out authenticated users
            return True

    return False


def require_registered_user_response(request):
    """Return a 401 JsonResponse if the request is not from a registered user, else None."""
    if not _is_registered_user(getattr(request, "user", None)):
        return JsonResponse({"error": _("Please log in")}, status=401)
    return None


def registered_api_login_required(view_func):
    """Decorator for AJAX/API mutation views requiring a registered user.

    Returns HTTP 401 JSON instead of redirecting to the HTML login page.
    """

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        error_response = require_registered_user_response(request)
        if error_response is not None:
            return error_response
        return view_func(request, *args, **kwargs)

    return _wrapped


def registered_api_method(method_func):
    """Decorator for class-based API view methods requiring a registered user."""

    @wraps(method_func)
    def _wrapped(self, request, *args, **kwargs):
        error_response = require_registered_user_response(request)
        if error_response is not None:
            return error_response
        return method_func(self, request, *args, **kwargs)

    return _wrapped


def registered_post_api_login_required(view_func):
    """Decorator requiring a registered user on POST requests (returns 401 JSON)."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if request.method == "POST":
            error_response = require_registered_user_response(request)
            if error_response is not None:
                return error_response
        return view_func(request, *args, **kwargs)

    return _wrapped


def registered_post_login_required(view_func):
    """Decorator requiring a registered user on POST requests (redirects to login)."""

    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if request.method == "POST" and not _is_registered_user(
            getattr(request, "user", None)
        ):
            return redirect_to_login(request.get_full_path(), login_url=settings.LOGIN_URL)
        return view_func(request, *args, **kwargs)

    return _wrapped


def registered_login_required(
    function=None, redirect_field_name="next", login_url=None
):
    """Decorator like django.contrib.auth.decorators.login_required but
    requiring a truly registered user, not just an auto-authenticated session.

    If the user fails the check, they are redirected to settings.LOGIN_URL with
    the usual "next" parameter preserved, so that after successful login they
    are returned to the originally requested URL.
    """
    actual_login_url = login_url or settings.LOGIN_URL
    decorator = user_passes_test(
        _is_registered_user,
        login_url=actual_login_url,
        redirect_field_name=redirect_field_name,
    )
    if function:
        return decorator(function)
    return decorator
