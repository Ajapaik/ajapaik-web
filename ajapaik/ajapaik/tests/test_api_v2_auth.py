from typing import Any
from unittest.mock import patch

import pytest
from allauth.account.models import EmailAddress
from django.contrib.auth.models import User
from django.core import mail
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

ME_URL = "/api/v2/me/"
LOGIN_URL = "/api/v2/auth/login/"
LOGOUT_URL = "/api/v2/auth/logout/"
REGISTRATIONS_URL = "/api/v2/auth/registrations/"
PASSWORD_RESETS_URL = "/api/v2/auth/password-resets/"
SETTINGS_URL = "/api/v2/me/settings/"
PASSWORD = "correct horse battery staple"


def _make_user(email: str, verified: bool = True) -> User:
    user = User.objects.create_user(username=get_random_string(12), email=email, password=PASSWORD)
    EmailAddress.objects.create(user=user, email=email, verified=verified, primary=True)
    return user


def _browser() -> APIClient:
    """A client that enforces CSRF and gets its token from /me/, as the frontend does."""
    client = APIClient(enforce_csrf_checks=True)
    client.get(ME_URL)
    return client


def _post(client: APIClient, url: str, data: dict[str, Any] | None = None) -> Any:
    token = client.cookies["csrftoken"].value
    return client.post(url, data or {}, format="json", HTTP_X_CSRFTOKEN=token)


@pytest.mark.django_db
def test_v2_auth_actions_require_csrf_token_from_anonymous_visitors() -> None:
    _make_user("csrf@example.com")
    client = APIClient(enforce_csrf_checks=True)

    for url in (LOGIN_URL, LOGOUT_URL, REGISTRATIONS_URL, PASSWORD_RESETS_URL):
        response = client.post(url, {"email": "csrf@example.com", "password": PASSWORD}, format="json")
        assert response.status_code == 403
        assert response.json()["detail"].startswith("CSRF Failed")
    assert client.get(ME_URL).json()["user"] is None


@pytest.mark.django_db
def test_v2_login_and_logout() -> None:
    user = _make_user("login@example.com")
    client = _browser()

    wrong = _post(client, LOGIN_URL, {"email": "login@example.com", "password": "wrong"})
    logged_in = _post(client, LOGIN_URL, {"email": "LOGIN@example.com", "password": PASSWORD})

    assert wrong.status_code == 400
    assert "non_field_errors" in wrong.json()
    assert logged_in.status_code == 200
    assert logged_in.json()["user"]["id"] == user.id
    assert client.get(ME_URL).json()["user"]["id"] == user.id

    logged_out = _post(client, LOGOUT_URL)

    assert logged_out.status_code == 200
    assert logged_out.json()["user"] is None
    assert client.get(ME_URL).json()["user"] is None


@pytest.mark.django_db
def test_v2_login_with_unverified_email_resends_verification_and_stays_logged_out() -> None:
    _make_user("unverified@example.com", verified=False)
    client = _browser()

    response = _post(client, LOGIN_URL, {"email": "unverified@example.com", "password": PASSWORD})

    assert response.status_code == 400
    assert response.json() == {
        "email": ["Please verify your e-mail address. We have sent you a verification link."]
    }
    assert [message.to for message in mail.outbox] == [["unverified@example.com"]]
    assert client.get(ME_URL).json()["user"] is None


@pytest.mark.django_db
def test_v2_registration_creates_account_and_sends_verification_email() -> None:
    _make_user("taken@example.com")
    client = _browser()
    body = {
        "email": "new@example.com",
        "first_name": "Ann",
        "last_name": "Smith",
        "password": PASSWORD,
        "captcha": "token",
    }

    without_captcha = _post(client, REGISTRATIONS_URL, {**body, "captcha": ""})
    with patch("django_recaptcha.fields.ReCaptchaField.validate", return_value=None):
        taken = _post(client, REGISTRATIONS_URL, {**body, "email": "taken@example.com"})
        weak = _post(client, REGISTRATIONS_URL, {**body, "password": "123"})
        created = _post(client, REGISTRATIONS_URL, body)

    assert "captcha" in without_captcha.json()
    assert "email" in taken.json()
    assert "password" in weak.json()
    assert created.status_code == 201
    assert created.json() == {
        "email_verification_required": True,
        "session": {"is_authenticated": False, "language": created.json()["session"]["language"], "user": None},
    }
    user = User.objects.get(email="new@example.com")
    assert (user.first_name, user.last_name) == ("Ann", "Smith")
    assert EmailAddress.objects.filter(user=user, verified=False).exists()
    assert [message.to for message in mail.outbox] == [["new@example.com"]]


@pytest.mark.django_db
def test_v2_password_reset_does_not_reveal_accounts() -> None:
    _make_user("reset@example.com")
    client = _browser()

    known = _post(client, PASSWORD_RESETS_URL, {"email": "reset@example.com"})
    unknown = _post(client, PASSWORD_RESETS_URL, {"email": "nobody@example.com"})
    invalid = _post(client, PASSWORD_RESETS_URL, {"email": "not-an-email"})

    assert known.status_code == unknown.status_code == 204
    assert invalid.status_code == 400
    assert [message.to for message in mail.outbox][0] == ["reset@example.com"]


@pytest.mark.django_db
def test_v2_my_settings_updates_only_given_settings_and_records_display_name() -> None:
    user = _make_user("settings@example.com")
    profile = user.profile
    profile.preferred_language = "et"
    profile.newsletter_consent = True
    profile.save()
    client = _browser()
    _post(client, LOGIN_URL, {"email": "settings@example.com", "password": PASSWORD})
    token = client.cookies["csrftoken"].value

    def patch_settings(data: dict[str, Any]) -> Any:
        return client.patch(SETTINGS_URL, data, format="json", HTTP_X_CSRFTOKEN=token)

    assert APIClient().patch(SETTINGS_URL, {"newsletter_consent": False}, format="json").status_code == 401
    assert client.patch(SETTINGS_URL, {"newsletter_consent": False}, format="json").status_code == 403
    invalid = patch_settings({"preferred_language": "xx", "newsletter_consent": None, "display_name": " "})
    updated = patch_settings({"display_name": " Ann ", "wikimedia_commons_rephoto_upload_consent": True})

    assert set(invalid.json()) == {"preferred_language", "newsletter_consent", "display_name"}
    assert updated.status_code == 200
    assert updated.json()["user"]["display_name"] == "Ann"
    assert updated.json()["user"]["settings"] == {
        "preferred_language": "et",
        "newsletter_consent": True,
        "wikimedia_commons_rephoto_upload_consent": True,
    }
    profile.refresh_from_db()
    assert (profile.display_name, profile.newsletter_consent) == ("Ann", True)
    assert list(profile.display_name_changes.values_list("display_name", flat=True)) == ["Ann"]
