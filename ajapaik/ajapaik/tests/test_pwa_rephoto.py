import json
from io import BytesIO
from unittest.mock import MagicMock, patch

import pytest
from django.contrib.auth.models import AnonymousUser, User
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import RequestFactory, override_settings
from django.utils import timezone
from django.utils.crypto import get_random_string
from PIL import Image

from ajapaik.ajapaik import views as ajapaik_views
from ajapaik.ajapaik.models import GeoTag, Licence, Photo, PhotoFlipSuggestion
from ajapaik.ajapaik.user_middleware import get_shared_anonymous_user
from ajapaik.ajapaik_upload.rephoto import views as rephoto_views


def _make_jpeg_bytes(width=32, height=24):
    buf = BytesIO()
    Image.new("RGB", (width, height), color=(120, 140, 160)).save(buf, format="JPEG")
    return buf.getvalue()


def _make_user(username="rephoto_tester", with_email=True):
    return User.objects.create_user(
        username=username,
        email=f"{username}@example.com" if with_email else "",
        password=get_random_string(16),
    )


def _make_photo(description="Historic view"):
    photo = Photo(description=description, width=800, height=600)
    photo.light_save()
    return photo


def _attach_user(request, user):
    request.user = user
    request.get_user = lambda: user
    return request


@pytest.mark.django_db
def test_frontpage_parses_valid_ajp_last_loc_cookie_and_ignores_invalid():
    user = _make_user("fp_cookie_user")
    rf = RequestFactory()
    captured = {}

    def fake_gallery(profile, cleaned_data, *args, **kwargs):
        captured.clear()
        captured.update(cleaned_data)
        return MagicMock(album=None, photos=[], page=1, max_page=1)

    with (
        patch(
            "ajapaik.ajapaik.views.get_filtered_data_for_gallery",
            side_effect=fake_gallery,
        ),
        patch("ajapaik.ajapaik.views.GalleryResultsSerializer") as mock_ser,
        patch(
            "ajapaik.ajapaik.views.render",
            side_effect=lambda req, tpl, ctx: ctx,
        ),
    ):
        mock_ser.return_value.data = {"photos": []}

        # 1. Valid URL-encoded cookie populates lat/lon and context fields
        req = _attach_user(rf.get("/?mode=rephoto"), user)
        req.COOKIES["ajp_last_loc"] = "59.437%2C24.7536%2C1700000000000"
        ctx = ajapaik_views.frontpage(req)
        assert ctx["cached_lat"] == pytest.approx(59.437)
        assert ctx["cached_lon"] == pytest.approx(24.7536)
        assert captured["lat"] == pytest.approx(59.437)
        assert captured["lon"] == pytest.approx(24.7536)

        # 2. Out-of-bounds coordinates are ignored safely
        req_oob = _attach_user(rf.get("/?mode=rephoto"), user)
        req_oob.COOKIES["ajp_last_loc"] = "999.0,24.7536"
        ctx_oob = ajapaik_views.frontpage(req_oob)
        assert ctx_oob["cached_lat"] is None
        assert ctx_oob["cached_lon"] is None

        # 3. Malformed cookie does not raise
        req_bad = _attach_user(rf.get("/?mode=rephoto"), user)
        req_bad.COOKIES["ajp_last_loc"] = "garbage-value"
        ctx_bad = ajapaik_views.frontpage(req_bad)
        assert ctx_bad["cached_lat"] is None


@pytest.mark.django_db
def test_frontpage_async_data_uses_ajp_last_loc_cookie_for_closest():
    user = _make_user("fp_async_cookie_user")
    rf = RequestFactory()
    captured = {}

    def fake_gallery(profile, cleaned_data, *args, **kwargs):
        captured.update(cleaned_data)
        return MagicMock()

    with (
        patch(
            "ajapaik.ajapaik.views.get_filtered_data_for_gallery",
            side_effect=fake_gallery,
        ),
        patch("ajapaik.ajapaik.views.GalleryResultsSerializer") as mock_ser,
    ):
        mock_ser.return_value.data = {"photos": []}
        req = _attach_user(rf.get("/frontpage-async/?order1=closest"), user)
        req.COOKIES["ajp_last_loc"] = "58.378%2C26.729"
        resp = ajapaik_views.frontpage_async_data(req)

    assert resp.status_code == 200
    assert captured["lat"] == pytest.approx(58.378)
    assert captured["lon"] == pytest.approx(26.729)


@pytest.mark.django_db
def test_rephoto_upload_flip_keeps_rephoto_unflipped_and_saves_accuracy(tmp_path):
    Licence.objects.get_or_create(id=17, defaults={"name": "CC BY 4.0"})
    user = _make_user("rephoto_flip_user")
    historic = _make_photo("Mirrored historic photo")
    assert historic.flip in (None, False)

    upload = SimpleUploadedFile(
        "rephoto.jpg", _make_jpeg_bytes(), content_type="image/jpeg"
    )
    rf = RequestFactory()
    req = _attach_user(
        rf.post(
            f"/rephoto-upload/{historic.id}/",
            {
                "lat": "59.4370",
                "lon": "24.7536",
                "yaw": "0",
                "accuracy": "8.5",
                "flip": "1",
                "description": "Test rephoto",
                "user_file[]": upload,
            },
        ),
        user,
    )

    with (
        override_settings(DEBUG=True, MEDIA_ROOT=str(tmp_path)),
        patch.object(Photo, "find_similar"),
        patch.object(Photo, "reverse_geocode_location"),
        patch("ajapaik.ajapaik_upload.rephoto.services._extract_and_save_data_from_exif"),
    ):
        resp = rephoto_views.rephoto_upload(req, historic.id)

    assert resp.status_code == 200
    payload = json.loads(resp.content)
    rephoto_id = payload["new_id"]
    assert rephoto_id is not None

    rephoto = Photo.objects.get(pk=rephoto_id)
    assert rephoto.rephoto_of_id == historic.id
    # Critical regression check: the new rephoto itself must NOT be flipped
    assert rephoto.flip is False
    assert rephoto.gps_accuracy == pytest.approx(8.5)

    geotag = GeoTag.objects.get(photo=historic, user=user.profile, origin=GeoTag.REPHOTO)
    assert geotag.photo_flipped is True
    assert geotag.azimuth == pytest.approx(360.0)

    assert PhotoFlipSuggestion.objects.filter(
        photo=historic, proposer=user.profile, flip=True
    ).exists()


@pytest.mark.django_db
def test_rephoto_upload_deduplicates_within_90s_and_by_client_upload_id(tmp_path):
    Licence.objects.get_or_create(id=17, defaults={"name": "CC BY 4.0"})
    user = _make_user("rephoto_dedup_user")
    historic = _make_photo("Dedup historic photo")
    cache.clear()
    rf = RequestFactory()

    with (
        override_settings(DEBUG=True, MEDIA_ROOT=str(tmp_path)),
        patch.object(Photo, "find_similar"),
        patch.object(Photo, "reverse_geocode_location"),
        patch("ajapaik.ajapaik_upload.rephoto.services._extract_and_save_data_from_exif"),
    ):
        # First upload
        req1 = _attach_user(
            rf.post(
                f"/rephoto-upload/{historic.id}/",
                {
                    "client_upload_id": "upload-abc-1",
                    "lat": "59.4370",
                    "lon": "24.7536",
                    "user_file[]": SimpleUploadedFile(
                        "rephoto1.jpg", _make_jpeg_bytes(), content_type="image/jpeg"
                    ),
                },
            ),
            user,
        )
        resp1 = rephoto_views.rephoto_upload(req1, historic.id)
        first_id = json.loads(resp1.content)["new_id"]

        # Same client_upload_id returns cached ID immediately
        req2 = _attach_user(
            rf.post(
                f"/rephoto-upload/{historic.id}/",
                {"client_upload_id": "upload-abc-1"},
            ),
            user,
        )
        resp2 = rephoto_views.rephoto_upload(req2, historic.id)
        assert json.loads(resp2.content)["new_id"] == first_id

        # Different client_upload_id within 90s with drifted GPS still deduplicates
        req3 = _attach_user(
            rf.post(
                f"/rephoto-upload/{historic.id}/",
                {
                    "client_upload_id": "upload-abc-2",
                    "lat": "59.4375",
                    "lon": "24.7540",
                    "user_file[]": SimpleUploadedFile(
                        "rephoto3.jpg", _make_jpeg_bytes(), content_type="image/jpeg"
                    ),
                },
            ),
            user,
        )
        resp3 = rephoto_views.rephoto_upload(req3, historic.id)
        assert json.loads(resp3.content)["new_id"] == first_id

    assert Photo.objects.filter(rephoto_of=historic, user=user.profile).count() == 1


@pytest.mark.django_db
def test_rephoto_upload_rejects_non_post_and_unauthenticated() -> None:
    historic = _make_photo("Auth check historic")
    anon = _make_user("_anon_rephoto_test", with_email=False)
    rf = RequestFactory()

    req_get = _attach_user(rf.get(f"/rephoto-upload/{historic.id}/"), anon)
    assert rephoto_views.rephoto_upload(req_get, historic.id).status_code == 405

    req_post = _attach_user(rf.post(f"/rephoto-upload/{historic.id}/", {}), anon)
    resp = rephoto_views.rephoto_upload(req_post, historic.id)
    assert "error" in json.loads(resp.content)

    # Cookieless AnonymousUser with shared readonly user from UserMiddleware
    req_anon_user = rf.post(f"/rephoto-upload/{historic.id}/", {})
    req_anon_user.user = AnonymousUser()
    req_anon_user.get_user = get_shared_anonymous_user
    resp_anon = rephoto_views.rephoto_upload(req_anon_user, historic.id)
    assert "error" in json.loads(resp_anon.content)
    assert Photo.objects.filter(rephoto_of=historic).count() == 0


@pytest.mark.django_db
def test_rephoto_upload_date_taken_sets_the_rephoto_date_not_the_originals(tmp_path):
    Licence.objects.get_or_create(id=17, defaults={"name": "CC BY 4.0"})
    user = _make_user("rephoto_date_user")
    historic = _make_photo("Dated historic photo")
    req = _attach_user(
        RequestFactory().post(
            f"/rephoto-upload/{historic.id}/",
            {
                "dateTaken": "31.12.2026 14:05",
                "user_file[]": SimpleUploadedFile("rephoto.jpg", _make_jpeg_bytes(), content_type="image/jpeg"),
            },
        ),
        user,
    )

    with (
        override_settings(DEBUG=True, MEDIA_ROOT=str(tmp_path)),
        patch.object(Photo, "find_similar"),
        patch("ajapaik.ajapaik_upload.rephoto.services._extract_and_save_data_from_exif"),
    ):
        rephoto_id = json.loads(rephoto_views.rephoto_upload(req, historic.id).content)["new_id"]

    historic.refresh_from_db()
    assert historic.date is None
    rephoto_date = timezone.localtime(Photo.objects.get(pk=rephoto_id).date)
    assert (rephoto_date.date().isoformat(), rephoto_date.hour, rephoto_date.minute) == ("2026-12-31", 14, 5)
