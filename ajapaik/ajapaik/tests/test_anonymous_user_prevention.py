from datetime import timedelta
from io import StringIO
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from allauth.socialaccount.models import SocialAccount
from django.conf import settings
from django.contrib.auth.models import AnonymousUser, User
from django.contrib.sessions.backends.db import SessionStore
from django.contrib.sessions.models import Session
from django.core.management import call_command
from django.http import HttpResponse
from django.test import RequestFactory
from django.utils import timezone
from django.utils.crypto import get_random_string

from ajapaik.ajapaik import api as ajapaik_api
from ajapaik.ajapaik import views as ajapaik_views
from ajapaik.ajapaik.decorators import _is_registered_user
from ajapaik.ajapaik.management.commands.delete_zero_data_users import (
    discover_user_and_profile_relations,
)
from ajapaik.ajapaik.models import Licence, Photo, PhotoFlipSuggestion, PhotoLike
from ajapaik.ajapaik.user_middleware import (
    AuthBackend,
    UserMiddleware,
    get_shared_anonymous_user,
    get_shared_anonymous_username,
    is_bot_request,
    is_shared_anonymous_user,
    reset_shared_anonymous_user_cache,
)
from ajapaik.ajapaik_curator import views as curator_views
from ajapaik.ajapaik_datings import views as dating_views
from ajapaik.ajapaik_face_recognition import views as face_views
from ajapaik.ajapaik_geotags import views as geotag_views
from ajapaik.ajapaik_object_recognition import views as object_views
from ajapaik.ajapaik_profile import views as profile_views
from ajapaik.ajapaik_upload import views as upload_views
from ajapaik.ajapaik_video import views as video_views


def _create_test_photo(description="Test photo", view_count=0):
    photo = Photo(description=description, view_count=view_count)
    photo.light_save()
    return photo


def _attach_middleware(request, user=None, session=None):
    request.user = user if user is not None else AnonymousUser()
    request.session = session if session is not None else SessionStore()
    UserMiddleware(lambda r: None).process_request(request)
    return request


# ---------------------------------------------------------------------------
# Pure unit tests (no DB required)
# ---------------------------------------------------------------------------


def test_is_bot_request_case_insensitive_and_modern_crawlers():
    rf = RequestFactory()
    for ua in (
        "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
        "googlebot/2.1",
        "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; GPTBot/1.2)",
        "ClaudeBot/1.0",
        "Mozilla/5.0 (compatible; Amazonbot/0.1)",
        "curl/8.4.0",
    ):
        req = rf.get("/", HTTP_USER_AGENT=ua)
        assert is_bot_request(req) is True, f"Expected bot match for UA={ua!r}"

    normal_req = rf.get(
        "/",
        HTTP_USER_AGENT=(
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
    )
    assert is_bot_request(normal_req) is False
    assert is_bot_request(rf.get("/")) is False


def test_is_registered_user_rules():
    assert _is_registered_user(None) is False
    assert _is_registered_user(AnonymousUser()) is False

    inactive_shared = SimpleNamespace(
        is_authenticated=True,
        is_active=False,
        is_staff=False,
        is_superuser=False,
        email="",
        username=get_shared_anonymous_username(),
    )
    assert _is_registered_user(inactive_shared) is False

    inactive_real = SimpleNamespace(
        is_authenticated=True,
        is_active=False,
        is_staff=False,
        is_superuser=False,
        email="alice@example.com",
        username="alice",
    )
    assert _is_registered_user(inactive_real) is False

    active_real = SimpleNamespace(
        is_authenticated=True,
        is_active=True,
        is_staff=False,
        is_superuser=False,
        email="alice@example.com",
        username="alice",
    )
    assert _is_registered_user(active_real) is True

    active_underscore_with_email = SimpleNamespace(
        is_authenticated=True,
        is_active=True,
        is_staff=False,
        is_superuser=False,
        email="legacy@example.com",
        username="_legacy_real",
    )
    assert _is_registered_user(active_underscore_with_email) is True


# ---------------------------------------------------------------------------
# DB-backed tests
# ---------------------------------------------------------------------------


@pytest.mark.django_db
def test_get_user_does_not_create_per_visitor_users_or_sessions():
    reset_shared_anonymous_user_cache()
    rf = RequestFactory()

    initial_sessions = Session.objects.count()
    users_returned = []

    for ua in (
        "Mozilla/5.0 Chrome/131.0",
        "UnknownScraper/9.9",
        "Googlebot/2.1",
        "GPTBot/1.0",
    ):
        req = _attach_middleware(rf.get("/", HTTP_USER_AGENT=ua))
        resolved = req.get_user()
        users_returned.append(resolved)
        # request.user must stay AnonymousUser (no auto-login!)
        assert req.user.is_anonymous is True
        assert req.user.is_authenticated is False
        # Session must never be created or dirtied by get_user()
        assert req.session.session_key is None
        assert req.session.modified is False

    assert len({u.pk for u in users_returned}) == 1
    shared = users_returned[0]
    assert shared.username == get_shared_anonymous_username()
    assert shared.is_active is False
    assert shared.has_usable_password() is False
    assert shared.profile.is_legit() is False
    assert is_shared_anonymous_user(shared) is True
    assert User.objects.filter(username__startswith="_").count() == 1
    assert Session.objects.count() == initial_sessions


@pytest.mark.django_db
def test_get_user_returns_authenticated_user_unchanged():
    reset_shared_anonymous_user_cache()
    alice = User.objects.create_user(
        username="alice",
        email="alice@example.com",
        password=get_random_string(16),
    )
    rf = RequestFactory()
    req = _attach_middleware(rf.get("/"), user=alice)

    assert req.get_user().pk == alice.pk
    assert User.objects.filter(username=get_shared_anonymous_username()).exists() is False


@pytest.mark.django_db
def test_auth_backend_never_mints_anonymous_users():
    reset_shared_anonymous_user_cache()
    valid_pass = get_random_string(16)
    wrong_pass = get_random_string(16)
    alice = User.objects.create_user(
        username="alice", email="alice@example.com", password=valid_pass
    )
    backend = AuthBackend()
    before_count = User.objects.count()

    # Passwordless calls (legacy session IDs or bot username) must return None and create nothing
    assert backend.authenticate(username="some_random_session_key_12345") is None
    assert backend.authenticate(username=settings.BOT_USERNAME) is None
    assert User.objects.count() == before_count

    # Password auth continues to work normally
    assert backend.authenticate(username="alice", password=wrong_pass) is None
    authed = backend.authenticate(username="alice", password=valid_pass)
    assert authed is not None
    assert authed.pk == alice.pk
    assert backend.authenticate(user=alice) == alice


@pytest.mark.django_db
def test_shared_anonymous_profile_blocks_accidental_updates():
    reset_shared_anonymous_user_cache()
    shared_user = get_shared_anonymous_user()
    profile = shared_user.profile
    assert profile.display_name is None

    profile.display_name = "ShouldNotPersist"
    profile.preferred_language = "et"
    profile.save()

    profile.refresh_from_db()
    assert profile.display_name is None
    assert profile.preferred_language is None


@pytest.mark.django_db
def test_mutation_views_reject_anonymous_and_legacy_session_users():
    reset_shared_anonymous_user_cache()
    rf = RequestFactory()
    legacy_anon = User.objects.create_user(username="_legacy_session_abc")

    for actor in (AnonymousUser(), legacy_anon):
        # Core views
        for view_fn in (
            ajapaik_views.public_add_album,
            ajapaik_views.public_add_area,
            ajapaik_views.update_like_state,
            dating_views.submit_dating,
            geotag_views.geotag_add,
            geotag_views.geotag_confirm,
            geotag_views.difficulty_feedback,
            curator_views.curator_update_my_album,
            curator_views.curator_photo_upload_handler,
            video_views.generate_still_from_video,
            object_views.add_annotation,
            object_views.update_annotation,
        ):
            req = _attach_middleware(rf.post("/"), user=actor)
            resp = view_fn(req)
            assert resp.status_code == 401, (
                f"{view_fn.__name__} allowed {actor!r} with status {resp.status_code}"
            )

        # Views taking an annotation_id argument
        for view_fn, method in (
            (face_views.add_rectangle_feedback, "post"),
            (face_views.update_annotation, "put"),
            (face_views.remove_annotation, "delete"),
            (object_views.remove_annotation, "delete"),
            (object_views.add_feedback, "post"),
        ):
            req = _attach_middleware(getattr(rf, method)("/"), user=actor)
            resp = view_fn(req, 1)
            assert resp.status_code == 401

        # add_subject POST
        req = _attach_middleware(rf.post("/"), user=actor)
        assert face_views.add_subject(req).status_code == 401

        # /me/ redirects to login instead of exposing shared anonymous profile
        req = _attach_middleware(rf.get("/me/"), user=actor)
        me_resp = profile_views.me(req)
        assert me_resp.status_code == 302
        assert settings.LOGIN_URL in me_resp["Location"]

        # DRF API views
        for api_cls in (
            ajapaik_api.RephotoUploadSettings,
            ajapaik_api.SubmitSimilarPhotos,
            ajapaik_api.Transcriptions,
            ajapaik_api.SubmitTranscriptionFeedback,
            ajapaik_api.UserSettings,
            ajapaik_api.ChangeProfileDisplayName,
            ajapaik_api.PhotoSuggestion,
            ajapaik_api.PhotoAppliedOperations,
        ):
            req = _attach_middleware(rf.post("/"), user=actor)
            resp = api_cls().post(req)
            assert resp.status_code == 401, f"{api_cls.__name__}.post allowed {actor!r}"

        for api_cls in (
            ajapaik_api.PhotoSuggestion,
            ajapaik_api.PhotoAppliedOperations,
        ):
            req = _attach_middleware(rf.get("/"), user=actor)
            resp = api_cls().get(req, 1)
            assert resp.status_code == 401, f"{api_cls.__name__}.get allowed {actor!r}"


def test_should_record_photo_view_returns_plain_bool_without_csrf_decorator() -> None:
    rf = RequestFactory()
    cookieless_req = rf.get("/photo/1/", HTTP_USER_AGENT="Mozilla/5.0 Chrome/131.0")
    cookieless_req.user = AnonymousUser()
    cookieless_req.session = SimpleNamespace(session_key=None)

    result = ajapaik_views._should_record_photo_view(cookieless_req)
    assert result is False
    assert isinstance(result, bool)
    assert not hasattr(ajapaik_views._should_record_photo_view, "__wrapped__")


@pytest.mark.django_db
def test_photo_slug_bot_and_cookieless_do_not_write_view_count_or_session():
    reset_shared_anonymous_user_cache()
    Licence.objects.get_or_create(id=17, defaults={"name": "CC BY 4.0"})
    photo = _create_test_photo(description="Test photo", view_count=0)
    rf = RequestFactory()
    fake_thumb = MagicMock(size=(800, 600))

    with (
        patch("ajapaik.ajapaik.views.get_thumbnail", return_value=fake_thumb),
        patch(
            "ajapaik.ajapaik.views.render",
            side_effect=lambda req, tpl, ctx: HttpResponse("ok"),
        ),
    ):
        # 1. Googlebot must not increment view_count or create a session/user
        bot_req = _attach_middleware(
            rf.get(f"/photo/{photo.id}/", HTTP_USER_AGENT="Googlebot/2.1")
        )
        bot_resp = ajapaik_views.photo_slug(bot_req, photo_id=photo.id)
        assert bot_resp.status_code == 200
        photo.refresh_from_db()
        assert photo.view_count == 0
        assert bot_req.session.session_key is None
        assert bot_req.session.modified is False

        # 2. Cookieless anonymous visitor gets a CSRF cookie without creating a django_session row
        anon_req = _attach_middleware(
            rf.get(f"/photo/{photo.id}/", HTTP_USER_AGENT="Mozilla/5.0 Chrome/131.0")
        )
        anon_resp = ajapaik_views.photo_slug(anon_req, photo_id=photo.id)
        assert anon_resp.status_code == 200
        assert settings.CSRF_COOKIE_NAME in anon_resp.cookies
        photo.refresh_from_db()
        assert photo.view_count == 0
        assert anon_req.session.session_key is None
        assert anon_req.session.modified is False

        # 3. Authenticated real user increments view_count once per session
        alice = User.objects.create_user(
            username="alice",
            email="alice@example.com",
            password=get_random_string(16),
        )
        session = SessionStore()
        auth_req = _attach_middleware(
            rf.get(f"/photo/{photo.id}/", HTTP_USER_AGENT="Mozilla/5.0 Chrome/131.0"),
            user=alice,
            session=session,
        )
        ajapaik_views.photo_slug(auth_req, photo_id=photo.id)
        photo.refresh_from_db()
        assert photo.view_count == 1

        # Second visit in same session is deduplicated
        auth_req_2 = _attach_middleware(
            rf.get(f"/photo/{photo.id}/", HTTP_USER_AGENT="Mozilla/5.0 Chrome/131.0"),
            user=alice,
            session=session,
        )
        ajapaik_views.photo_slug(auth_req_2, photo_id=photo.id)
        photo.refresh_from_db()
        assert photo.view_count == 1


@pytest.mark.django_db
def test_delete_zero_data_users_discovers_critical_relations():
    relations = discover_user_and_profile_relations()
    labels = {label for _model, _attname, label in relations}

    expected_fragments = (
        "ajapaik.GeoTag.user_id",
        "ajapaik.PhotoLike.profile_id",
        "ajapaik.PhotoFlipSuggestion.proposer_id",
        "ajapaik.PhotoInvertSuggestion.proposer_id",
        "ajapaik.PhotoRotationSuggestion.proposer_id",
        "ajapaik.Transcription.user_id",
        "ajapaik.ProfileMergeToken.source_profile_id",
        "ajapaik.ProfileMergeToken.target_profile_id",
        "ajapaik_face_recognition.FaceRecognitionRectangle.user_id",
        "ajapaik_object_recognition.ObjectDetectionAnnotation.user_id",
        "socialaccount.SocialAccount.user_id",
        "account.EmailAddress.user_id",
        "django_comments.Comment.user_id",
    )
    for fragment in expected_fragments:
        assert fragment in labels, f"Missing relation check for {fragment}"


@pytest.mark.django_db
def test_delete_zero_data_users_command_safety_and_batching():
    reset_shared_anonymous_user_cache()
    old_ts = timezone.now() - timedelta(days=5)
    photo = _create_test_photo(description="Cleanup test photo")

    # Eligible legacy zero-data anonymous accounts (3 total)
    eligible = []
    for i in range(3):
        u = User.objects.create_user(username=f"_old_session_{i}_xyz")
        User.objects.filter(pk=u.pk).update(date_joined=old_ts)
        eligible.append(u.pk)

    # Protected accounts that MUST NOT be deleted
    protected = {}

    # 1. Fresh underscore account (< min_age_days)
    u_fresh = User.objects.create_user(username="_fresh_session_abc")
    protected["fresh"] = u_fresh.pk

    # 2. Reserved system accounts (even if old)
    u_shared = get_shared_anonymous_user()
    User.objects.filter(pk=u_shared.pk).update(date_joined=old_ts)
    protected["shared_anon"] = u_shared.pk

    u_bot = User.objects.create_user(username=f"_bot_{settings.BOT_USERNAME}")
    User.objects.filter(pk=u_bot.pk).update(date_joined=old_ts)
    protected["bot"] = u_bot.pk

    # 3. Real registered user with zero contributions
    u_real = User.objects.create_user(username="real_user_no_data")
    User.objects.filter(pk=u_real.pk).update(date_joined=old_ts)
    protected["real_user"] = u_real.pk

    # 4. Underscore user with email
    u_email = User.objects.create_user(
        username="_has_email_abc", email="person@example.com"
    )
    User.objects.filter(pk=u_email.pk).update(date_joined=old_ts)
    protected["with_email"] = u_email.pk

    # 5. Underscore user with Profile display_name
    u_name = User.objects.create_user(username="_has_name_abc")
    User.objects.filter(pk=u_name.pk).update(date_joined=old_ts)
    u_name.profile.display_name = "Named User"
    u_name.profile.save()
    protected["with_display_name"] = u_name.pk

    # 6. Underscore user with non-zero score
    u_score = User.objects.create_user(username="_has_score_abc")
    User.objects.filter(pk=u_score.pk).update(date_joined=old_ts)
    u_score.profile.score = 10
    u_score.profile.save()
    protected["with_score"] = u_score.pk

    # 7. Underscore user with PhotoLike
    u_like = User.objects.create_user(username="_has_like_abc")
    User.objects.filter(pk=u_like.pk).update(date_joined=old_ts)
    PhotoLike.objects.create(photo=photo, profile=u_like.profile, level=1)
    protected["with_like"] = u_like.pk

    # 8. Underscore user with PhotoFlipSuggestion (missed by old cleanup script!)
    u_flip = User.objects.create_user(username="_has_flip_abc")
    User.objects.filter(pk=u_flip.pk).update(date_joined=old_ts)
    PhotoFlipSuggestion.objects.create(
        photo=photo, proposer=u_flip.profile, flip=True
    )
    protected["with_flip"] = u_flip.pk

    # 9. Underscore user with SocialAccount (missed by old cleanup script!)
    u_social = User.objects.create_user(username="_has_social_abc")
    User.objects.filter(pk=u_social.pk).update(date_joined=old_ts)
    SocialAccount.objects.create(user=u_social, provider="google", uid="uid-123")
    protected["with_social"] = u_social.pk

    # Dry-run must not delete anything
    dry_out = StringIO()
    call_command("delete_zero_data_users", stdout=dry_out)
    assert "[DRY-RUN]" in dry_out.getvalue()
    assert "3" in dry_out.getvalue()
    assert User.objects.filter(pk__in=eligible).count() == 3

    # Apply with batch_size=2 to exercise multi-batch keyset pagination
    apply_out = StringIO()
    call_command(
        "delete_zero_data_users",
        apply=True,
        batch_size=2,
        min_age_days=1,
        sleep=0,
        stdout=apply_out,
    )
    assert "Deleted 3 zero-data anonymous users in 2 batch(es)" in apply_out.getvalue()

    # All 3 eligible accounts are gone
    assert User.objects.filter(pk__in=eligible).count() == 0

    # Every single protected account is untouched
    for label, uid in protected.items():
        assert User.objects.filter(pk=uid).exists(), (
            f"Protected account '{label}' (id={uid}) was unexpectedly deleted!"
        )


@pytest.mark.django_db
def test_registered_user_succeeds_through_mutation_decorators():
    reset_shared_anonymous_user_cache()
    alice = User.objects.create_user(
        username="alice_ok",
        email="alice_ok@example.com",
        password=get_random_string(16),
    )
    photo = _create_test_photo("Like target")
    rf = RequestFactory()

    # @registered_api_login_required allows registered user to like a photo
    like_req = _attach_middleware(
        rf.post("/photo/like/", {"photo": photo.id}), user=alice
    )
    like_resp = ajapaik_views.update_like_state(like_req)
    assert like_resp.status_code == 200
    assert PhotoLike.objects.filter(photo=photo, profile=alice.profile).exists()

    # @registered_api_method allows registered user to save UserSettings
    settings_req = _attach_middleware(
        rf.post(
            "/api/v1/user-settings/",
            {"preferredLanguage": "et", "newsletterConsent": "True"},
        ),
        user=alice,
    )
    settings_resp = ajapaik_api.UserSettings().post(settings_req)
    assert settings_resp.status_code == 200
    alice.profile.refresh_from_db()
    assert alice.profile.preferred_language == "et"

    # @registered_login_required on /me/ redirects registered user to their profile
    me_req = _attach_middleware(rf.get("/me/"), user=alice)
    me_resp = profile_views.me(me_req)
    assert me_resp.status_code == 302
    assert f"/{alice.profile.id}" in me_resp["Location"]


@pytest.mark.django_db
def test_user_upload_post_redirects_unauthenticated_to_login():
    reset_shared_anonymous_user_cache()
    rf = RequestFactory()
    legacy_anon = User.objects.create_user(username="_legacy_upload_anon")

    for actor in (AnonymousUser(), legacy_anon):
        for view_fn, path in (
            (upload_views.user_upload, "/user-upload/"),
            (upload_views.user_upload_add_album, "/user-upload-add-album/"),
        ):
            req = _attach_middleware(rf.post(path, {}), user=actor)
            resp = view_fn(req)
            assert resp.status_code == 302
            assert settings.LOGIN_URL in resp["Location"]


@pytest.mark.django_db
def test_profile_user_view_never_marks_shared_profile_as_current_user():
    reset_shared_anonymous_user_cache()
    shared = get_shared_anonymous_user()
    rf = RequestFactory()
    req = _attach_middleware(rf.get(f"/user/{shared.profile.id}/"))

    with patch(
        "ajapaik.ajapaik_profile.views.render",
        side_effect=lambda r, tpl, ctx: ctx,
    ):
        ctx = profile_views.user(req, shared.profile.id)

    assert ctx["is_current_user"] is False
