from pathlib import Path
from types import SimpleNamespace

from allauth.socialaccount.templatetags.socialaccount import ProviderLoginURLNode
from django.contrib.auth.models import AnonymousUser
from django.template.loader import render_to_string
from django.test.client import RequestFactory

from ajapaik.ajapaik_auth.views import login_modal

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

    assert '<button type="button"' in html
    assert 'id="ajp-header-profile"' in html
    assert 'class="ajp-header-login-btn"' in html
    assert "ajp-header-login-label" in html
    assert "Log in" in html
    assert "ajp-header-logged-in-dot" not in html
    assert "ajp-header-logout-form" not in html
    assert 'id="ajp-session-expired-banner"' in html
    assert '<output class="ajp-session-banner-text">' in html
    assert 'id="ajp-session-expired-login-btn"' in html
    assert 'id="ajp-session-expired-dismiss-btn"' in html
    assert 'id="ajp-auth-prompt-modal"' in html
    assert "ajp-social-login-btn" in html


def test_header_renders_clear_login_button_for_non_legit_profile(monkeypatch):
    non_legit_user = SimpleNamespace(
        is_authenticated=True,
        profile=SimpleNamespace(is_legit=False, get_display_name=""),
    )
    html = _render_header(non_legit_user, monkeypatch=monkeypatch)

    assert "ajp-header-login-btn" in html
    assert "ajp-header-logged-in-dot" not in html
    assert 'id="ajp-session-expired-banner"' in html
    assert 'id="ajp-auth-prompt-modal"' in html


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
    assert 'id="ajp-auth-prompt-modal"' not in html


def test_core_js_registers_session_tracking_and_global_401_handlers():
    core_js = (APP_ROOT / "static" / "js" / "ajp-core.js").read_text(encoding="utf-8")

    assert "ajp_was_logged_in" in core_js
    assert "ajp_session_banner_dismissed" in core_js
    assert "window.openAuthModal" in core_js
    assert "window.handleAuthRequired" in core_js
    assert "window.requireAuthForUrl" in core_js
    assert "#ajp-auth-prompt-modal" in core_js
    assert 'a[href^="/geotag"]' in core_js
    assert "$(document).ajaxError" in core_js
    assert "jqXHR?.status === 401" in core_js
    assert "response.status === 401" in core_js
    assert "#ajp-header-logout-form" in core_js
    assert "#ajp-session-expired-banner" in core_js
    assert "#ajp-session-expired-login-btn" in core_js
    assert "#ajp-session-expired-dismiss-btn" in core_js


def test_login_modal_accepts_safe_relative_next_and_renders_geotag_prompt(monkeypatch):
    monkeypatch.setattr(
        ProviderLoginURLNode,
        "render",
        lambda self, context: "/accounts/login/",
    )
    rf = RequestFactory()
    request = rf.get(
        "/login-modal/",
        {"type": "geotag", "next": "/geotag/?photo=42"},
        HTTP_REFERER="/",
    )
    request.user = AnonymousUser()
    response = login_modal(request)
    html = response.content.decode("utf-8")

    assert response.status_code == 200
    assert "Log in to geotag pictures" in html
    assert 'value="/geotag/?photo=42"' in html
    assert 'data-dismiss="modal"' in html
    assert "ajp-social-login-btn" in html


def test_login_modal_rejects_external_next_url(monkeypatch):
    monkeypatch.setattr(
        ProviderLoginURLNode,
        "render",
        lambda self, context: "/accounts/login/",
    )
    rf = RequestFactory()
    request = rf.get(
        "/login-modal/",
        {"type": "map", "next": "https://evil.example/phish"},
        HTTP_REFERER="/?album=7",
    )
    request.user = AnonymousUser()
    response = login_modal(request)
    html = response.content.decode("utf-8")

    assert response.status_code == 200
    assert "Log in to view the map" in html
    assert "evil.example" not in html
    assert 'value="/?album=7"' in html


def test_frontpage_and_selection_guard_geotag_launch_for_anonymous_users():
    frontpage_js = (APP_ROOT / "static" / "js" / "ajp-frontpage.js").read_text(
        encoding="utf-8"
    )
    selection_js = (APP_ROOT / "static" / "js" / "ajp-selection.js").read_text(
        encoding="utf-8"
    )

    assert "window.requireAuthForUrl" in frontpage_js
    assert "window.requireAuthForUrl" in selection_js


def test_request_utils_suppresses_generic_toast_on_401():
    request_utils_js = (APP_ROOT / "static" / "js" / "request-utils.js").read_text(
        encoding="utf-8"
    )

    assert "response?.status !== 401" in request_utils_js


def test_styles_define_login_button_and_session_banner_rules():
    css = (APP_ROOT / "static" / "css" / "ajp-style.css").read_text(encoding="utf-8")

    assert ".ajp-header-login-btn" in css
    assert ".ajp-header-logged-in-dot" in css
    assert "#ajp-session-expired-banner" in css
    assert ".ajp-social-login-btn" in css
    assert ".ajp-auth-modal" in css
    assert ".ajp-login-modal-dialog" in css
    assert "prefers-reduced-motion" in css


def test_all_contributing_triggers_and_modals_use_unified_auth_modal():
    toolbox_html = (APP_ROOT / "templates" / "_toolbox.html").read_text(
        encoding="utf-8"
    )
    transcriber_html = (
        APP_ROOT / "templates" / "transcriber" / "_transcriber.html"
    ).read_text(encoding="utf-8")
    rephoto_modal_html = (
        APP_ROOT / "templates" / "rephoto_upload" / "_rephoto_upload_modal_content.html"
    ).read_text(encoding="utf-8")
    frontpage_html = (
        APP_ROOT / "templates" / "common" / "frontpage.html"
    ).read_text(encoding="utf-8")
    tagger_js = (
        APP_ROOT / "static" / "js" / "annotations" / "annotation.tagger.js"
    ).read_text(encoding="utf-8")

    assert "window.openAuthModal('contribute')" in toolbox_html
    assert "window.openAuthModal('add-dating')" in toolbox_html
    assert "window.openAuthModal('rephoto_upload')" in toolbox_html
    assert "{% if datings_count %}{{ datings_count }}{% endif %}" in toolbox_html
    assert "window.openAuthModal('transcribe')" in transcriber_html
    assert "window.openAuthModal('contribute')" in tagger_js
    assert 'include "authentication/_login_modal_content.html"' in rephoto_modal_html
    assert 'include "authentication/_login_modal_content.html"' in frontpage_html


def test_estonian_translation_present_for_session_expired_banner():
    po_text = (
        APP_ROOT / "locale" / "et" / "LC_MESSAGES" / "django.po"
    ).read_text(encoding="utf-8")
    po_js_text = (
        APP_ROOT / "locale" / "et" / "LC_MESSAGES" / "djangojs.po"
    ).read_text(encoding="utf-8")

    assert (
        'msgid "You are no longer logged in. Log in to save your contributions."'
        in po_text
    )
    assert (
        'msgstr "Sa ei ole enam sisse logitud. Kaastööde salvestamiseks logi sisse."'
        in po_text
    )
    assert 'msgid "Log in to geotag pictures"' in po_text
    assert 'msgstr "Piltide kaardistamiseks logi sisse"' in po_text
    assert 'msgid "Log in to view the map"' in po_text
    assert 'msgstr "Kaardi vaatamiseks logi sisse"' in po_text
    assert 'msgid "Log in to contribute"' in po_text
    assert 'msgstr "Kaasa aitamiseks logi sisse"' in po_text
    assert 'msgid "Password"\nmsgstr "Parool"' in po_text
    assert 'msgid "Log in"\nmsgstr "Logi sisse"' in po_js_text


def test_dater_plugin_uses_modern_safe_panel_markup_and_styles():
    dater_js = (APP_ROOT / "static" / "js" / "ajp-dater-plugin.js").read_text(
        encoding="utf-8"
    )
    dater_css = (APP_ROOT / "static" / "css" / "ajp-dater-plugin.css").read_text(
        encoding="utf-8"
    )

    assert "ajp-dater-header" in dater_js
    assert "ajp-dater-header-close-button" in dater_js
    assert "ajp-dater-actions" in dater_js
    assert "1878 | 1902.02 | 1991.08.21" in dater_js
    assert "find('#ajp-dater-input')" in dater_js
    assert "</div><br>" not in dater_js
    assert "</br>" not in dater_js
    assert 'onclick="window.confirmDating(' not in dater_js
    assert "<h1>" not in dater_js

    assert ".ajp-dater-header" in dater_css
    assert ".ajp-dater-previous-item" in dater_css
    assert ".ajp-dater-submit-btn" in dater_css
    assert ".ajp-dater-cancel-btn" in dater_css
    assert "prefers-reduced-motion" in dater_css
