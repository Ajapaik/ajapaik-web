# http://docs.djangoproject.com/en/dev/topics/http/middleware/
# http://docs.djangoproject.com/en/dev/topics/auth/
import logging
from functools import partial

from django.conf import settings
from django.contrib.auth import login, logout
from django.contrib.auth.models import User
from django.core.exceptions import ObjectDoesNotExist
from django.db import IntegrityError
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger(__name__)

DEFAULT_ANONYMOUS_USER_USERNAME = "_ajapaik_anonymous_readonly"

# Process-local cache of the single shared read-only anonymous user's PK.
# Avoids repeated lookups by username and lets Profile.save() guard against
# accidental writes without issuing extra DB queries.
_cached_anonymous_user_id = None


def get_shared_anonymous_username() -> str:
    return getattr(
        settings, "ANONYMOUS_USER_USERNAME", DEFAULT_ANONYMOUS_USER_USERNAME
    )


def get_system_reserved_usernames() -> set:
    """Usernames of shared system accounts that must never be deleted by cleanup."""
    bot_username = getattr(settings, "BOT_USERNAME", "search_engine_user")
    return {
        get_shared_anonymous_username(),
        f"_bot_{bot_username}",
        bot_username,
    }


def reset_shared_anonymous_user_cache() -> None:
    global _cached_anonymous_user_id
    _cached_anonymous_user_id = None


def is_shared_anonymous_user_id(user_id) -> bool:
    return (
        user_id is not None
        and _cached_anonymous_user_id is not None
        and user_id == _cached_anonymous_user_id
    )


def is_shared_anonymous_user(user) -> bool:
    if user is None or getattr(user, "is_anonymous", False):
        return True
    if is_shared_anonymous_user_id(getattr(user, "pk", None)):
        return True
    username = getattr(user, "username", "") or ""
    return username in get_system_reserved_usernames()


def is_bot_request(request) -> bool:
    """Return True when the request User-Agent matches a configured bot signature."""
    user_agent = (request.META.get("HTTP_USER_AGENT") or "").lower()
    if not user_agent:
        return False
    bot_agents = getattr(settings, "BOT_USER_AGENTS", ())
    return any(sig.lower() in user_agent for sig in bot_agents)


def get_shared_anonymous_user() -> User:
    """Return the single shared read-only User/Profile pair for unauthenticated reads.

    Using a single inactive system account preserves compatibility with legacy
    views that call ``request.get_user().profile`` without creating a new
    ``auth_user``, ``project_profile``, or ``django_session`` row per visitor.
    """
    global _cached_anonymous_user_id
    username = get_shared_anonymous_username()

    if _cached_anonymous_user_id is not None:
        user = (
            User.objects.select_related("profile")
            .filter(pk=_cached_anonymous_user_id, username=username)
            .first()
        )
        if user is not None:
            return user
        _cached_anonymous_user_id = None

    try:
        user, created = User.objects.get_or_create(
            username=username,
            defaults={"is_active": False, "email": ""},
        )
        if created:
            user.set_unusable_password()
            user.save(update_fields=["password"])
    except IntegrityError:
        # Another worker created the shared row concurrently.
        user = User.objects.get(username=username)

    if user.is_active:
        user.is_active = False
        user.save(update_fields=["is_active"])

    # Ensure the associated Profile row exists (normally created by post_save signal).
    from ajapaik.ajapaik.models import Profile

    Profile.objects.get_or_create(user=user)
    user = User.objects.select_related("profile").get(pk=user.pk)
    _cached_anonymous_user_id = user.pk
    return user


def get_user(request):
    """Return the authenticated user or the shared read-only anonymous user.

    Never creates per-session ``auth_user`` rows, never calls ``login()``, and
    never writes to ``request.session``. ``request.user`` remains Django's
    standard ``AnonymousUser`` for unauthenticated visitors.
    """
    if request.user and request.user.is_authenticated:
        return request.user

    cached = getattr(request, "_ajapaik_resolved_user", None)
    if cached is not None:
        return cached

    shared_user = get_shared_anonymous_user()
    request._ajapaik_resolved_user = shared_user
    return shared_user


def set_user(request, user):
    logout(request)
    login(
        request=request,
        user=user,
        backend="allauth.account.auth_backends.AuthenticationBackend",
    )

    return user


class UserMiddleware(MiddlewareMixin):
    def process_request(self, request):
        request.get_user = partial(get_user, request)
        request.set_user = partial(set_user, request)


class AuthBackend:
    """Authentication backend supporting password and pre-validated User logins.

    Legacy automatic creation of ``_<session>_<rand>`` anonymous accounts has
    been removed to prevent unbounded growth of ``auth_user``/``project_profile``.
    """

    def authenticate(self, request=None, username=None, password=None, user=None):
        if user is not None:
            return user
        if password is not None and username is not None:
            try:
                matched_user = User.objects.get(username=username)
                if matched_user.check_password(password):
                    return matched_user
                return None
            except ObjectDoesNotExist:
                return None
        return None

    def get_user(self, user_id):
        try:
            return User.objects.get(pk=user_id)
        except User.DoesNotExist:
            return None
