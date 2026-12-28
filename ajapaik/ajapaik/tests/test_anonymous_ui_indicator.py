from pathlib import Path
from types import SimpleNamespace

from allauth.socialaccount.templatetags.socialaccount import ProviderLoginURLNode
from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test.client import RequestFactory

APP_ROOT = Path(__file__).resolve().parent.parent


def _render_header(user, monkeypatch=None):
    if monkeypatch is not None:
        monkeypatch.setattr(
            ProviderLoginURLNode,
            "render",
            lambda self, context: "/accounts/login/",
        )
    rf = RequestFactory()
    request = rf.get("/")
    request.user = user
    request.session = {}
    context = {
        "LANGUAGE_CODE": "en",
        "LANGUAGES": [("et", "Estonian"), ("en", "English")],
    }
    return render_to_string("core/_header.html", context, request=request)


def test_header_renders_clear_login_button_and_session_banner_for_anonymous_user(
    monkeypatch,
):
    html = _render_header(AnonymousUser(), monkeypatch=monkeypatch)

    assert 'id="ajp-header-profile"' in html
    assert 'class="ajp-header-login-btn"' in html
    assert "ajp-header-login-label" in html
    assert "Log in" in html
    assert "ajp-header-logged-in-dot" not in html
    assert "ajp-header-logout-form" not in html
    assert 'id="ajp-session-expired-banner"' in html
    assert 'role="status"' in html
    assert 'aria-live="polite"' in html
    assert 'id="ajp-session-expired-login-btn"' in html
    assert 'id="ajp-session-expired-dismiss-btn"' in html


def test_header_renders_clear_login_button_for_non_legit_profile(monkeypatch):
    non_legit_user = SimpleNamespace(
        is_authenticated=True,
        profile=SimpleNamespace(is_legit=False, get_display_name=""),
    )
    html = _render_header(non_legit_user, monkeypatch=monkeypatch)

    assert "ajp-header-login-btn" in html
    assert "ajp-header-logged-in-dot" not in html
    assert 'id="ajp-session-expired-banner"' in html


def test_header_renders_logged_in_indicator_and_logout_form_for_legit_user():
    legit_user = SimpleNamespace(
        is_authenticated=True,
        profile=SimpleNamespace(is_legit=True, get_display_name="Mari Maasikas"),
    )
    html = _render_header(legit_user)

    assert "ajp-header-profile-logged-in" in html
    assert "ajp-header-logged-in-dot" in html
    assert "Mari Maasikas" in html
    assert 'id="ajp-header-logout-form"' in html
    assert "ajp-header-login-btn" not in html
    assert 'id="ajp-session-expired-banner"' not in html


def test_core_js_registers_session_tracking_and_global_401_handlers():
    core_js = (APP_ROOT / "static" / "js" / "ajp-core.js").read_text(encoding="utf-8")

    assert "ajp_was_logged_in" in core_js
    assert "ajp_session_banner_dismissed" in core_js
    assert "window.handleAuthRequired" in core_js
    assert "$(document).ajaxError" in core_js
    assert "jqXHR.status === 401" in core_js
    assert "response.status === 401" in core_js
    assert "#ajp-header-logout-form" in core_js
    assert "#ajp-session-expired-banner" in core_js
    assert "#ajp-session-expired-login-btn" in core_js
    assert "#ajp-session-expired-dismiss-btn" in core_js


def test_request_utils_suppresses_generic_toast_on_401():
    request_utils_js = (APP_ROOT / "static" / "js" / "request-utils.js").read_text(
        encoding="utf-8"
    )

    assert "response.status !== 401" in request_utils_js


def test_styles_define_login_button_and_session_banner_rules():
    css = (APP_ROOT / "static" / "css" / "ajp-style.css").read_text(encoding="utf-8")

    assert ".ajp-header-login-btn" in css
    assert ".ajp-header-logged-in-dot" in css
    assert "#ajp-session-expired-banner" in css
    assert "prefers-reduced-motion" in css


def test_estonian_translation_present_for_session_expired_banner():
    po_text = (
        APP_ROOT / "locale" / "et" / "LC_MESSAGES" / "django.po"
    ).read_text(encoding="utf-8")

    assert (
        'msgid "You are no longer logged in. Log in to save your contributions."'
        in po_text
    )
    assert (
        'msgstr "Sa ei ole enam sisse logitud. Kaastööde salvestamiseks logi sisse."'
        in po_text
    )
