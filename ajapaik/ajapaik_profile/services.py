from dataclasses import dataclass, fields

from allauth.account import app_settings as account_settings
from allauth.account.adapter import get_adapter
from allauth.account.forms import LoginForm, ResetPasswordForm
from allauth.account.forms import SignupForm as AllauthSignupForm
from allauth.account.utils import complete_signup
from allauth.utils import get_form_class
from django import forms
from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, AnonymousUser, User
from django.db import transaction
from django.http import HttpRequest
from django.utils.translation import get_language

from ajapaik.ajapaik.decorators import _is_registered_user
from ajapaik.ajapaik.models import Profile, ProfileDisplayNameChange


@dataclass(frozen=True)
class CurrentSession:
    """The visitor of the current request, as the frontend needs to know it."""

    language: str
    profile: Profile | None

    @property
    def is_authenticated(self) -> bool:
        return self.profile is not None


@dataclass(frozen=True)
class Credentials:
    email: str
    password: str


@dataclass(frozen=True)
class NewAccount:
    email: str
    first_name: str
    last_name: str
    password: str
    captcha: str = ""


@dataclass(frozen=True)
class ProfileSettingsChanges:
    """Settings to change; ``None`` leaves a setting unchanged."""

    display_name: str | None = None
    preferred_language: str | None = None
    newsletter_consent: bool | None = None
    wikimedia_commons_rephoto_upload_consent: bool | None = None


class AccountFormInvalid(Exception):
    """An allauth form rejected the input. ``errors`` maps field names to messages."""

    def __init__(self, errors: dict[str, list[str]]) -> None:
        super().__init__(errors)
        self.errors = errors


class EmailNotVerified(Exception):
    """The password was correct, but the e-mail address is not verified yet.

    allauth has (re)sent the verification e-mail and the user is not logged in.
    """


def get_current_session(user: AbstractBaseUser | AnonymousUser) -> CurrentSession:
    """Session of ``user``. Anonymous visitors and unregistered pseudo users have no profile."""
    profile = user.profile if _is_registered_user(user) else None
    return CurrentSession(language=get_language() or settings.LANGUAGE_CODE, profile=profile)


def _form_errors(form: forms.Form, renamed_fields: dict[str, str]) -> dict[str, list[str]]:
    errors: dict[str, list[str]] = {}
    for field, messages in form.errors.items():
        errors.setdefault(renamed_fields.get(field, field), []).extend(str(message) for message in messages)
    return errors


def log_in(request: HttpRequest, credentials: Credentials) -> User:
    """Log in with e-mail and password, using allauth's rules and login attempt limits.

    Raises ``AccountFormInvalid`` or ``EmailNotVerified``.
    """
    form = LoginForm(
        data={"login": credentials.email, "password": credentials.password},
        request=request,
    )
    if not form.is_valid():
        raise AccountFormInvalid(_form_errors(form, {"login": "email"}))
    form.login(request)
    if request.user.pk != form.user.pk:
        raise EmailNotVerified
    return form.user


def log_out(request: HttpRequest) -> None:
    get_adapter(request).logout(request)


def sign_up(request: HttpRequest, new_account: NewAccount) -> User:
    """Create an account with the signup form configured for allauth, then send the verification e-mail.

    The user is logged in only if e-mail verification is not mandatory. Raises ``AccountFormInvalid``.
    """
    form_class = get_form_class(account_settings.FORMS, "signup", AllauthSignupForm)
    form = form_class(
        data={
            "email": new_account.email,
            "first_name": new_account.first_name,
            "last_name": new_account.last_name,
            "password1": new_account.password,
            "password2": new_account.password,
            "g-recaptcha-response": new_account.captcha,
        }
    )
    if not form.is_valid():
        raise AccountFormInvalid(_form_errors(form, {"password1": "password", "password2": "password"}))
    with transaction.atomic():
        user = form.save(request)
    complete_signup(request, user, account_settings.EMAIL_VERIFICATION, None)
    return user


def request_password_reset(request: HttpRequest, email: str) -> None:
    """Send a password reset e-mail. Does not reveal whether an account exists for ``email``."""
    form = ResetPasswordForm(data={"email": email})
    if form.is_valid():
        form.save(request)


def update_profile_settings(profile: Profile, changes: ProfileSettingsChanges) -> Profile:
    """Apply ``changes`` to ``profile``. Display name changes are also recorded in their history."""
    changed_fields = [field.name for field in fields(changes) if getattr(changes, field.name) is not None]
    if not changed_fields:
        return profile
    with transaction.atomic():
        for field_name in changed_fields:
            setattr(profile, field_name, getattr(changes, field_name))
        profile.save(update_fields=[*changed_fields, "modified"])
        if changes.display_name is not None:
            ProfileDisplayNameChange.objects.create(profile=profile, display_name=changes.display_name)
    return profile
