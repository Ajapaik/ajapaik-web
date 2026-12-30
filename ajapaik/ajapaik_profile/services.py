from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, AnonymousUser
from django.utils.translation import get_language

from ajapaik.ajapaik.decorators import _is_registered_user
from ajapaik.ajapaik.models import Profile


@dataclass(frozen=True)
class CurrentSession:
    """The visitor of the current request, as the frontend needs to know it."""

    language: str
    profile: Profile | None

    @property
    def is_authenticated(self) -> bool:
        return self.profile is not None


def get_current_session(user: AbstractBaseUser | AnonymousUser) -> CurrentSession:
    """Session of ``user``. Anonymous visitors and unregistered pseudo users have no profile."""
    profile = user.profile if _is_registered_user(user) else None
    return CurrentSession(language=get_language() or settings.LANGUAGE_CODE, profile=profile)
