from types import SimpleNamespace

from django.core.cache import cache
from django.template.loader import render_to_string
from django.test import override_settings
from django.test.client import RequestFactory
from django.utils import translation

from ajapaik.ajapaik.views import get_general_info_modal_content


def test_general_info_modal_renders_estonian_stats_without_10min_notice_or_get_user():
    cached_stats = {
        "photos_count": 417,
        "contributing_users_count": 3,
        "photos_geotagged_count": 18,
        "rephotos_count": 60,
        "rephotographing_users_count": 2,
        "photos_with_rephotos_count": 46,
        "person_annotation_count": 5,
        "person_annotation_count_with_person_album": 0,
        "person_annotation_count_with_subject_data": 5,
    }
    cache.set("general_info_modal_cache", cached_stats, 60)
    try:
        rf = RequestFactory()
        request = rf.get("/general-info-modal-content/")

        def _forbid_get_user():
            raise AssertionError("get_general_info_modal_content should not call request.get_user()")

        request.get_user = _forbid_get_user

        with translation.override("et"):
            response = get_general_info_modal_content(request)
        html = response.content.decode("utf-8")

        assert response.status_code == 200
        assert (
            "Ajapaigas on <b>417</b> ajaloolist pilti, millest <b>18</b> pilti on ära kaardistatud "
            "<b>3</b> kasutaja abiga, ning <b>60</b> ülepildistust <b>46</b> pildile, mille on "
            "teinud <b>2</b> kasutajat."
        ) in html
        assert (
            "Ajapaigas olevatel piltidel on tuvastatud <b>5</b> nägu, isik on tuvastatud "
            "<b>0</b> puhul, vanuseklass või sugu on märgitud <b>5</b> näole."
        ) in html
        assert "historic pictures, out of which" not in html
        assert "faces detected on the pictures" not in html
        assert "10 minuti tagant" not in html
        assert "every 10 minutes" not in html
        assert '<div class="row">' not in html
    finally:
        cache.delete("general_info_modal_cache")


def test_album_info_modal_blocktrans_renders_in_estonian():
    context = {
        "album": SimpleNamespace(id=1, name="Testalbum", description=""),
        "album_curators": [],
        "total_photo_count": 10,
        "geotagging_user_count": 3,
        "geotagged_photo_count": 4,
        "user_geotagged_photo_count": 2,
        "rephoto_user_count": 2,
        "user_made_all_rephotos": False,
        "rephoto_count": 5,
        "rephotographed_photo_count": 3,
        "user_rephoto_count": 1,
        "user_rephotographed_photo_count": 1,
        "nearby_albums": [],
        "user": SimpleNamespace(is_superuser=False),
        "share_gallery_link": "https://ajapaik.ee/",
        "share_map_link": "https://ajapaik.ee/",
        "share_game_link": "https://ajapaik.ee/",
    }
    with translation.override("et"):
        html = render_to_string("info/_info_modal_content.html", context)

    assert "Albumis on 10 ajaloolist pilti," in html
    assert "3 kasutajat on pannud" in html
    assert "4 pilti kaardile." in html
    assert "2 pildile selles albumis." in html
    assert "2 kasutajat on teinud" in html
    assert "5 ülepildistust" in html
    assert "3 pildile selles albumis." in html
    assert "picture on the map." not in html
    assert "picture in this album." not in html
    assert "for 3 picture in the album." not in html


def test_user_info_templates_blocktrans_render_in_estonian():
    context = {
        "curated_pictures": 2,
        "geotagged_pictures": 5,
        "geotag_confirmations": 3,
        "rephotos": 4,
        "rephotos_link": "/?rephotosBy=1",
        "rephotographed_pictures": 2,
        "commented_pictures": 3,
        "datings": 2,
        "face_annotations": 6,
        "face_annotations_pictures": 3,
        "object_annotations": 7,
        "object_annotations_pictures": 4,
        "transcriptions": 2,
        "similar_pictures": 3,
        "photo_likes": 9,
        "photo_suggestions": 4,
        "user_points": 42,
        "favorites_link": "/?favorites=1",
    }
    with translation.override("et"):
        current_html = render_to_string("user/_current_user_info.html", context)
        other_html = render_to_string("user/_user_info.html", context)

    for html in (current_html, other_html):
        assert "kureerinud <b>2</b> pilti" in html
        assert "pakkunud asukohti <b>5</b> pildile" in html
        assert "kinnitanud <b>3</b> pildi asukohad" in html
        assert 'teinud <b><a href="/?rephotosBy=1">4 ülepildistust</a></b>' in html
        assert "kommenteerinud <b>3</b> pilti" in html
        assert "märgendanud <b>6</b> nägu" in html
        assert "märgendanud <b>7</b> objekti" in html
        assert "<b>4</b> pildil" in html
        assert "transkribeerinud teksti <b>2</b> pildil" in html
        assert "ühendanud omavahel <b>3</b> sarnast pilti" in html
        assert "märkinud lemmikuks <b>9</b> pilti" in html
        assert "lisanud kategooriaid <b>4</b> pildile" in html
        assert "suggested location" not in html
        assert "favorited <b>" not in html
        assert "categorized <b>" not in html

    assert "Sul on kokku <b>42</b> punkti" in current_html
    assert "kogunud <b>42</b> punkti" in other_html
    assert "<b>7</b> pildil" not in other_html


@override_settings(
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage",
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    },
)
def test_account_templates_blocktrans_render_in_estonian():
    rf = RequestFactory()
    request = rf.get("/")
    request.user = SimpleNamespace(
        is_authenticated=False,
        profile=SimpleNamespace(is_legit=False),
    )
    with translation.override("et"):
        confirm_html = render_to_string(
            "account/email_confirm.html",
            {
                "confirmation": SimpleNamespace(
                    email_address=SimpleNamespace(
                        email="test@example.com",
                        user=SimpleNamespace(
                            username="testuser",
                            profile=SimpleNamespace(display_name="Test Kasutaja"),
                        ),
                    ),
                    key="dummy-key",
                ),
            },
            request=request,
        )
        confirm_expired_html = render_to_string(
            "account/email_confirm.html",
            {"confirmation": None},
            request=request,
        )
        reset_done_html = render_to_string(
            "account/password_reset_done.html",
            {},
            request=request,
        )
        reset_invalid_html = render_to_string(
            "account/password_reset_from_key.html",
            {"token_fail": True},
            request=request,
        )

    assert "Palun kinnita, et" in confirm_html
    assert "e-posti aadress." in confirm_html
    assert "E-posti kinnitamislink on aegunud või vigane." in confirm_expired_html
    assert "Saatsime Sulle e-kirja." in reset_done_html
    assert "Salasõna lähtestamise link oli kehtetu" in reset_invalid_html


@override_settings(
    STATICFILES_STORAGE="django.contrib.staticfiles.storage.StaticFilesStorage",
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    },
)
def test_base_bootstrap_mapview_og_description_blocktrans_renders_in_estonian():
    rf = RequestFactory()
    request = rf.get("/map/")
    request.user = SimpleNamespace(
        is_authenticated=False,
        profile=SimpleNamespace(is_legit=False),
    )
    request.session = {}
    with translation.override("et"):
        html = render_to_string(
            "core/base_bootstrap.html",
            {
                "title": "Kaart",
                "is_mapview": True,
                "total_photo_count": 10,
                "geotagging_user_count": 3,
                "geotagged_photo_count": 4,
                "LANGUAGE_CODE": "et",
                "LANGUAGES": [("et", "Estonian"), ("en", "English")],
            },
            request=request,
        )

    assert "3 kasutajat on pannud" in html
    assert "4 pilti kaardile." in html
    assert "users have put" not in html
    assert "pictures on the map." not in html
