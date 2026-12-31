import io
import zipfile
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from django.contrib.auth.models import Group, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import RequestFactory
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

import ajapaik.ajapaik_upload.csv_import.views as csv_import_views
from ajapaik.ajapaik.api_v2.permissions import CSV_UPLOADERS_GROUP
from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo
from ajapaik.ajapaik_curator.services import CuratorSearchParams, run_curator_search
from ajapaik.ajapaik_upload.csv_import.services import import_photos_from_csv

MY_ALBUMS_URL = "/api/v2/curator/my-albums/"
CSV_IMPORT_URL = "/api/v2/csv-imports/"
MY_IMPORTS_URL = "/api/v2/curator/my-imports/"
SELECTABLE_ALBUMS_URL = "/api/v2/curator/selectable-albums/"
PARENT_ALBUMS_URL = "/api/v2/curator/parent-albums/"
SEARCH_URL = "/api/v2/curator/search/"
UPLOADS_URL = "/api/v2/curator/uploads/"
ME_URL = "/api/v2/me/"
CSV_HEADER = "file,album,person_album\n"


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=get_random_string(16),
    )


def _make_album(user: User, name: str, **kwargs: Any) -> Album:
    album = Album(name=name, profile=user.profile, atype=kwargs.pop("atype", Album.CURATED), **kwargs)
    album.light_save()
    return album


def _client_for(user: User, enforce_csrf: bool = False) -> APIClient:
    client = APIClient(enforce_csrf_checks=enforce_csrf)
    client.force_login(user)
    return client


def _with_csrf(client: APIClient) -> dict[str, str]:
    token = get_random_string(32)
    client.cookies["csrftoken"] = token
    return {"HTTP_X_CSRFTOKEN": token}


def _csv_uploader(username: str = "csv_uploader") -> User:
    user = _make_user(username)
    user.groups.add(Group.objects.get_or_create(name=CSV_UPLOADERS_GROUP)[0])
    return user


def _zip_bytes(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, content in members.items():
            archive.writestr(name, content)
    return buffer.getvalue()


@pytest.mark.django_db
def test_v2_endpoints_ask_anonymous_and_pseudo_users_to_log_in() -> None:
    pseudo_user = User.objects.create_user(username="_session_xyz", password=get_random_string(16))
    pseudo_client = APIClient()
    pseudo_client.force_login(pseudo_user)
    for client in (APIClient(), pseudo_client):
        response = client.get(MY_ALBUMS_URL)
        assert response.status_code == 401
        assert response["WWW-Authenticate"] == "Session"
        assert client.put(f"{MY_ALBUMS_URL}1/", {"name": "x"}).status_code == 401
        assert client.post(CSV_IMPORT_URL, {}).status_code == 401
        for url in (MY_IMPORTS_URL, SELECTABLE_ALBUMS_URL, PARENT_ALBUMS_URL):
            assert client.get(url).status_code == 401
        assert client.post(SEARCH_URL, {}).status_code == 401
        assert client.post(UPLOADS_URL, {}).status_code == 401


@pytest.mark.django_db
def test_v2_my_albums_lists_only_own_curated_and_person_albums() -> None:
    user = _make_user("v2_owner")
    other = _make_user("v2_other")
    older = _make_album(user, "Older curated")
    newer = _make_album(user, "Newer person", atype=Album.PERSON)
    _make_album(user, "Own auto import", atype=Album.AUTO)
    _make_album(other, "Someone else's")

    response = _client_for(user).get(MY_ALBUMS_URL)

    assert response.status_code == 200
    assert response.data["count"] == 2
    assert [item["id"] for item in response.data["results"]] == [newer.id, older.id]
    assert set(response.data["results"][0]) == {"id", "name", "photo_count"}


@pytest.mark.django_db
def test_v2_update_my_album_enforces_csrf() -> None:
    user = _make_user("v2_csrf")
    album = _make_album(user, "Original")
    client = _client_for(user, enforce_csrf=True)

    response = client.put(f"{MY_ALBUMS_URL}{album.id}/", {"name": "Changed"}, format="json")

    assert response.status_code == 403
    album.refresh_from_db()
    assert album.name == "Original"


@pytest.mark.django_db
@patch("ajapaik.ajapaik_curator.services.update_album_search_index")
def test_v2_update_my_album_replaces_fields_and_validates_parent(mock_index: Any) -> None:
    user = _make_user("v2_editor")
    other = _make_user("v2_stranger")
    parent = _make_album(user, "Parent", is_public=True)
    album = _make_album(user, "Child", description="Old", open=True)
    private_foreign = _make_album(other, "Private", is_public=False, open=False)
    foreign_album = _make_album(other, "Not mine")
    client = _client_for(user, enforce_csrf=True)
    csrf = _with_csrf(client)
    url = f"{MY_ALBUMS_URL}{album.id}/"

    response = client.put(
        url, {"name": "Renamed", "parent_album_id": parent.id}, format="json", **csrf
    )

    assert response.status_code == 200
    assert response.data["parent_changed"] is True
    assert response.data["album"]["name"] == "Renamed"
    assert response.data["album"]["parent_album_id"] == parent.id
    album.refresh_from_db()
    # Omitted optional fields are reset, matching the legacy full-update semantics.
    assert (album.description, album.open, album.is_public) == ("", False, False)

    invalid = client.put(
        url, {"name": "Renamed", "parent_album_id": private_foreign.id}, format="json", **csrf
    )
    assert invalid.status_code == 400
    assert "parent_album_id" in invalid.data
    album.refresh_from_db()
    assert album.subalbum_of_id == parent.id

    not_owned = client.put(
        f"{MY_ALBUMS_URL}{foreign_album.id}/", {"name": "Hijack"}, format="json", **csrf
    )
    assert not_owned.status_code == 404
    assert "error" not in not_owned.data


@pytest.mark.django_db
@patch("ajapaik.ajapaik.models.connections")
def test_v2_create_my_album_with_parent_and_location(mock_connections: Any) -> None:
    user = _make_user("v2_creator")
    other = _make_user("v2_closed_owner")
    parent = _make_album(other, "Open parent", open=True)
    closed = _make_album(other, "Closed", is_public=True, open=False)
    client = _client_for(user)

    response = client.post(
        MY_ALBUMS_URL,
        {"name": "Grandma", "type": "person", "parent_album_id": parent.id, "area_lat": 58.38, "area_lng": 26.72},
        format="json",
    )

    assert response.status_code == 201, response.data
    album = Album.objects.get(pk=response.data["id"])
    assert (album.profile_id, album.atype, album.subalbum_of_id, album.is_public) == (
        user.profile.id, Album.PERSON, parent.id, False
    )
    assert (album.geography.y, album.geography.x) == (58.38, 26.72)
    assert response.data["parent_album_name"] == "Open parent"
    assert client.post(MY_ALBUMS_URL, {"name": "x", "parent_album_id": closed.id}, format="json").status_code == 400
    assert client.post(MY_ALBUMS_URL, {"name": "x", "type": "auto"}, format="json").status_code == 400
    assert _client_for(user).get(MY_ALBUMS_URL).data["results"][0]["name"] == "Grandma"


@pytest.mark.django_db
def test_v2_csv_import_requires_csv_uploaders_group() -> None:
    superuser = User.objects.create_superuser(
        username="v2_admin", email="admin@example.com", password=get_random_string(16)
    )
    client = _client_for(superuser)
    csv_file = SimpleUploadedFile("import.csv", CSV_HEADER.encode())

    assert client.post(CSV_IMPORT_URL, {"csv_file": csv_file}).status_code == 403


@pytest.mark.django_db
def test_v2_csv_import_validates_upload_and_reports_row_errors(settings: Any, tmp_path: Path) -> None:
    settings.MEDIA_ROOT = str(tmp_path)
    (tmp_path / "uploads").mkdir()
    client = _client_for(_csv_uploader())

    missing_column = client.post(
        CSV_IMPORT_URL, {"csv_file": SimpleUploadedFile("a.csv", b"file,album\nx.jpg,1\n")}
    )
    assert missing_column.status_code == 400
    assert "csv_file" in missing_column.data

    not_a_zip = client.post(
        CSV_IMPORT_URL,
        {
            "csv_file": SimpleUploadedFile("a.csv", CSV_HEADER.encode()),
            "zip_file": SimpleUploadedFile("a.zip", b"not a zip"),
        },
    )
    assert not_a_zip.status_code == 400
    assert "zip_file" in not_a_zip.data

    response = client.post(
        CSV_IMPORT_URL,
        {"csv_file": SimpleUploadedFile("a.csv", f"{CSV_HEADER}missing.jpg,,\n".encode())},
    )
    assert response.status_code == 200
    assert response.data["success"] is False
    assert response.data["imported_photo_ids"] == []
    assert response.data["errors"][0]["code"] == "missing_files"
    assert response.data["errors"][0]["items"] == ["missing.jpg"]


@pytest.mark.django_db
def test_csv_import_rejects_archive_paths_outside_import_folder(
    settings: Any, tmp_path: Path
) -> None:
    media_root = tmp_path / "media"
    (media_root / "uploads").mkdir(parents=True)
    settings.MEDIA_ROOT = str(media_root)
    user = _csv_uploader("zip_slip")
    archive = SimpleUploadedFile(
        "evil.zip", _zip_bytes({"../escaped.jpg": b"x", "ok.jpg": b"y"})
    )

    result = import_photos_from_csv([CSV_HEADER.strip(), "ok.jpg,,"], archive, user.profile)

    assert result.rejected
    assert result.errors[0]["list"] == ["../escaped.jpg"]
    assert not (media_root / "escaped.jpg").exists()
    assert not (media_root / "uploads" / "ok.jpg").exists()
    assert list(media_root.iterdir()) == [media_root / "uploads"]

    client = _client_for(user)
    archive.seek(0)
    response = client.post(
        CSV_IMPORT_URL,
        {"csv_file": SimpleUploadedFile("a.csv", CSV_HEADER.encode()), "zip_file": archive},
    )
    assert response.status_code == 400
    assert response.data["errors"][0]["code"] == "unsafe_archive_paths"


@pytest.mark.django_db
def test_legacy_csv_import_view_renders_shared_import_result(settings: Any, tmp_path: Path) -> None:
    settings.MEDIA_ROOT = str(tmp_path)
    (tmp_path / "uploads").mkdir()
    user = _csv_uploader("legacy_csv")
    request = RequestFactory().post(
        "/csv-import/",
        {"csv_file": SimpleUploadedFile("a.csv", f"{CSV_HEADER}missing.jpg,,\n".encode())},
    )
    request.user = user
    request.get_user = lambda: user

    with patch("ajapaik.ajapaik_upload.csv_import.views.render") as mock_render:
        csv_import_views.csv_import(request)

    context = mock_render.call_args.args[2]
    assert context["success"] is None
    assert context["errors"][0]["message"] == (
        "Some files are missing from disk, thus they were not added:"
    )
    assert context["errors"][0]["list"] == ["missing.jpg"]


@pytest.mark.django_db
def test_v2_schema_endpoint_is_staff_only() -> None:
    staff = _make_user("schema_staff")
    staff.is_staff = True
    staff.save(update_fields=["is_staff"])

    assert APIClient().get("/api/v2/schema/").status_code == 401
    assert _client_for(_make_user("schema_user")).get("/api/v2/schema/").status_code == 403
    response = _client_for(staff).get("/api/v2/schema/")
    assert response.status_code == 200
    assert b"/api/v2/csv-imports/" in response.content


def test_v2_openapi_schema_is_valid_and_limited_to_v2(tmp_path: Path) -> None:
    schema_file = tmp_path / "schema.yml"

    call_command("spectacular", "--validate", "--fail-on-warn", "--file", str(schema_file))

    paths = yaml.safe_load(schema_file.read_text(encoding="utf-8"))["paths"]
    assert set(paths) == {
        "/api/v2/me/",
        "/api/v2/me/settings/",
        "/api/v2/me/photo-selection/",
        "/api/v2/me/photo-selection/photos/",
        "/api/v2/auth/login/",
        "/api/v2/auth/logout/",
        "/api/v2/auth/registrations/",
        "/api/v2/auth/password-resets/",
        "/api/v2/curator/my-albums/",
        "/api/v2/curator/my-albums/{album_id}/",
        "/api/v2/curator/my-imports/",
        "/api/v2/curator/selectable-albums/",
        "/api/v2/curator/parent-albums/",
        "/api/v2/curator/search/",
        "/api/v2/curator/uploads/",
        "/api/v2/csv-imports/",
        "/api/v2/photos/",
        "/api/v2/map/photos/",
        "/api/v2/statistics/",
        "/api/v2/photos/{photo_id}/",
        "/api/v2/photos/{photo_id}/like/",
        "/api/v2/photos/{photo_id}/rephotos/",
        "/api/v2/photos/{photo_id}/datings/",
        "/api/v2/datings/{dating_id}/confirmations/",
        "/api/v2/photos/{photo_id}/geotags/",
        "/api/v2/photos/{photo_id}/geotag-confirmations/",
        "/api/v2/geotagging/next-photo/",
        "/api/v2/users/{user_id}/",
        "/api/v2/photos/{photo_id}/similar-photos/",
        "/api/v2/similar-photo-pairs/next/",
        "/api/v2/photo-similarities/",
        "/api/v2/videos/{video_id}/",
        "/api/v2/videos/{video_id}/stills/",
        "/api/v2/photos/{photo_id}/geotagging/",
        "/api/v2/photos/{photo_id}/geotagging-skips/",
        "/api/v2/photos/{photo_id}/difficulty-feedback/",
        "/api/v2/photos/{photo_id}/comments/",
        "/api/v2/comments/{comment_id}/",
        "/api/v2/comments/{comment_id}/reaction/",
        "/api/v2/albums/",
        "/api/v2/albums/{album_id}/",
        "/api/v2/album-photo-additions/",
        "/api/v2/albums/{album_id}/leaderboard/",
        "/api/v2/leaderboard/",
        "/api/v2/photos/{photo_id}/annotations/",
        "/api/v2/photos/{photo_id}/face-annotations/",
        "/api/v2/face-annotations/{annotation_id}/",
        "/api/v2/face-annotations/{annotation_id}/feedback/",
        "/api/v2/photos/{photo_id}/object-annotations/",
        "/api/v2/object-annotations/{annotation_id}/",
        "/api/v2/object-annotations/{annotation_id}/feedback/",
        "/api/v2/people/",
        "/api/v2/photos/{photo_id}/transcriptions/",
        "/api/v2/transcriptions/{transcription_id}/confirmations/",
        "/api/v2/photos/{photo_id}/categories/",
        "/api/v2/photos/{photo_id}/transformations/",
    }


@pytest.mark.django_db
def test_v2_my_album_detail_is_owner_only_and_includes_parent_name() -> None:
    user = _make_user("v2_detail_owner")
    parent = _make_album(user, "Parent album", is_public=True)
    album = _make_album(user, "Child album", subalbum_of=parent)
    other_album = _make_album(_make_user("v2_detail_other"), "Not yours", is_public=True)
    client = _client_for(user)

    response = client.get(f"{MY_ALBUMS_URL}{album.id}/")

    assert response.status_code == 200
    assert response.data["parent_album_id"] == parent.id
    assert response.data["parent_album_name"] == "Parent album"
    assert client.get(f"{MY_ALBUMS_URL}{parent.id}/").data["parent_album_name"] is None
    assert client.get(f"{MY_ALBUMS_URL}{other_album.id}/").status_code == 404


@pytest.mark.django_db
def test_v2_my_imports_lists_own_auto_albums_with_photo_counts() -> None:
    user = _make_user("v2_importer")
    older = _make_album(user, "First import", atype=Album.AUTO)
    newer = _make_album(user, "Second import", atype=Album.AUTO)
    _make_album(user, "Curated", atype=Album.CURATED)
    _make_album(_make_user("v2_other_importer"), "Other import", atype=Album.AUTO)
    for _ in range(2):
        photo = Photo(description="Imported")
        photo.light_save()
        AlbumPhoto.objects.create(album=older, photo=photo)

    response = _client_for(user).get(MY_IMPORTS_URL)

    assert response.status_code == 200
    assert [(item["id"], item["photo_count"]) for item in response.data["results"]] == [
        (newer.id, 0),
        (older.id, 2),
    ]


@pytest.mark.django_db
def test_v2_selectable_albums_match_curator_rules() -> None:
    user = _make_user("v2_selector")
    other = _make_user("v2_selector_other")
    own_private = _make_album(user, "A own private", is_public=False)
    others_public = _make_album(other, "B others public", is_public=True)
    others_open = _make_album(other, "C others open", is_public=False, open=True)
    _make_album(other, "D others private", is_public=False)
    _make_album(user, "E own import", atype=Album.AUTO, is_public=True)

    response = _client_for(user).get(SELECTABLE_ALBUMS_URL)

    assert response.status_code == 200
    assert [item["id"] for item in response.data["results"]] == [
        own_private.id,
        others_public.id,
        others_open.id,
    ]


@pytest.mark.django_db
def test_v2_parent_albums_filters_by_name_and_exclude() -> None:
    user = _make_user("v2_parent_picker")
    other = _make_user("v2_parent_other")
    own_public = _make_album(user, "Tallinn streets", is_public=True)
    others_open = _make_album(other, "Tallinn harbour", open=True)
    _make_album(user, "Tallinn sub", is_public=True, subalbum_of=own_public)
    _make_album(user, "Tallinn private", is_public=False)
    _make_album(other, "Tallinn closed", is_public=True)
    _make_album(user, "Tartu", is_public=True)
    client = _client_for(user)

    response = client.get(PARENT_ALBUMS_URL, {"q": "tallinn"})
    assert response.status_code == 200
    assert {item["id"] for item in response.data} == {own_public.id, others_open.id}

    response = client.get(PARENT_ALBUMS_URL, {"q": "tallinn", "exclude": [own_public.id]})
    assert [item["id"] for item in response.data] == [others_open.id]

    assert client.get(PARENT_ALBUMS_URL, {"exclude": "abc"}).status_code == 400


def test_curator_search_params_translate_to_driver_query() -> None:
    form_data = {
        "fullSearch": "tallinn",
        "useMUIS": True,
        "useDIGAR": False,
        "useMKA": False,
        "useETERA": False,
        "useFlickr": True,
        "useUTLIB": False,
        "useFinna": False,
        "useCommons": False,
        "useEuropeana": False,
        "useFotis": False,
        "referenceCodeOnly": False,
        "driverPage": None,
        "filterExisting": False,
        "ids": [],
    }

    assert CuratorSearchParams.from_form_data(form_data).as_driver_query() == form_data


@pytest.mark.django_db
def test_v2_search_validates_and_queries_selected_archives() -> None:
    client = _client_for(_make_user("v2_searcher"))
    with patch("ajapaik.ajapaik_curator.services.FlickrCommonsDriver") as flickr:
        flickr.return_value.transform_response.return_value = (
            '{"result": {"firstRecordViews": [{"id": "f1"}]}}'
        )
        response = client.post(SEARCH_URL, {"full_search": "tallinn", "use_flickr": True}, format="json")

    assert response.status_code == 200
    assert response.data == {"result": {"firstRecordViews": [{"id": "f1"}]}}
    query = flickr.return_value.search.call_args.args[0]
    assert query["fullSearch"] == "tallinn"
    assert query["driverPage"] == 1
    assert flickr.return_value.transform_response.call_args.args[1] is True

    assert client.post(SEARCH_URL, {"driver_page": 0}, format="json").status_code == 400


def test_curator_search_without_text_skips_full_text_archives() -> None:
    with patch("ajapaik.ajapaik_curator.services.FlickrCommonsDriver") as flickr:
        assert run_curator_search(CuratorSearchParams(use_flickr=True)) == "{}"
    flickr.assert_not_called()


def _upload_photo(external_id: str = "1", **overrides: Any) -> dict[str, Any]:
    photo = {
        "id": external_id,
        "image_url": f"https://archive.example/{external_id}.jpg",
        "identifying_number": f"TA {external_id}",
        "url_to_record": f"https://archive.example/record/{external_id}",
        "institution": "Test Archive",
    }
    photo.update(overrides)
    return photo


@pytest.mark.django_db
def test_v2_upload_validates_albums_and_photos() -> None:
    user = _make_user("v2_uploader")
    other = _make_user("v2_upload_other")
    own_album = _make_album(user, "Own", is_public=False)
    others_private = _make_album(other, "Private", is_public=False)
    others_import = _make_album(other, "Import", atype=Album.AUTO)
    client = _client_for(user)

    def post(**payload: Any) -> Any:
        body = {"photos": [_upload_photo()], "album_ids": [own_album.id], **payload}
        return client.post(UPLOADS_URL, body, format="json")

    with patch("ajapaik.ajapaik.api_v2.curator.views.upload_curator_photos") as upload:
        assert "album_ids" in post(album_ids=[own_album.id, others_private.id]).data
        assert "album_ids" in post(album_ids=[]).data
        assert "auto_album_id" in post(auto_album_id=others_import.id).data
        assert "photos" in post(photos=[]).data
        assert "photos" in post(photos=[_upload_photo(image_url="")]).data
        assert "photos" in post(photos=[_upload_photo(rotated=300)]).data
    upload.assert_not_called()


@pytest.mark.django_db
def test_v2_upload_sends_photos_in_one_call_and_returns_results_in_order() -> None:
    user = _make_user("v2_bulk_uploader")
    album = _make_album(user, "Target", is_public=True)
    auto_album = _make_album(user, "Previous import", atype=Album.AUTO)
    legacy_context = {
        "photos": {
            "0": {"success": True, "message": "OK"},
            "1": {"success": False, "error": "Could not download"},
        },
        "album_id": album.id,
        "auto_album_id": auto_album.id,
        "total_points_for_curating": 50,
    }

    with patch(
        "ajapaik.ajapaik_curator.uploads.upload_curator_selection", return_value=legacy_context
    ) as upload:
        response = _client_for(user).post(
            UPLOADS_URL,
            {
                "photos": [_upload_photo("1"), _upload_photo("2", persons=["Jaan"])],
                "album_ids": [album.id],
                "auto_album_id": auto_album.id,
                "etera_token": "token",
            },
            format="json",
        )

    assert response.status_code == 200
    assert response.data == {
        "album_id": album.id,
        "auto_album_id": auto_album.id,
        "total_points_for_curating": 50,
        "photos": [
            {"success": True, "message": "OK", "error": None},
            {"success": False, "message": None, "error": "Could not download"},
        ],
    }
    upload.assert_called_once()
    profile, selection, album_ids, auto_album_id, etera_token, game_url = upload.call_args.args
    assert profile == user.profile
    assert list(selection) == ["0", "1"]
    assert selection["1"]["imageUrl"] == "https://archive.example/2.jpg"
    assert selection["1"]["identifyingNumber"] == "TA 2"
    assert selection["1"]["persons"] == ["Jaan"]
    assert (album_ids, auto_album_id, etera_token) == ([album.id], auto_album.id, "token")
    assert game_url.startswith("http://testserver/")


@pytest.mark.django_db
def test_v2_returns_json_to_browsers_instead_of_browsable_html() -> None:
    client = _client_for(_make_user("v2_browser"))

    response = client.get(MY_ALBUMS_URL, HTTP_ACCEPT="text/html,application/xhtml+xml,*/*;q=0.8")

    assert response.status_code == 200
    assert response["Content-Type"] == "application/json"


@pytest.mark.django_db
def test_v2_unknown_paths_return_json_404() -> None:
    for client in (APIClient(), _client_for(_make_user("v2_lost"))):
        response = client.get("/api/v2/does-not-exist/")
        assert response.status_code == 404
        assert response["Content-Type"] == "application/json"
        assert response.json() == {"detail": "Not found."}


@pytest.mark.django_db
def test_v2_unexpected_errors_return_json_500_and_are_logged(caplog: Any) -> None:
    client = _client_for(_make_user("v2_crash"))

    with patch("ajapaik.ajapaik.api_v2.curator.views.get_my_albums", side_effect=RuntimeError("boom")):
        response = client.get(MY_ALBUMS_URL)

    assert response.status_code == 500
    assert response["Content-Type"] == "application/json"
    assert response.json() == {"detail": "Internal server error."}
    assert any(
        record.name == "django.request" and record.exc_info and str(record.exc_info[1]) == "boom"
        for record in caplog.records
    )


@pytest.mark.django_db
def test_v2_me_for_anonymous_visitor_sets_csrf_cookie_and_is_not_cached() -> None:
    client = APIClient()
    pseudo_user = User.objects.create_user(username="_session_abc", password=get_random_string(16))

    response = client.get(ME_URL, HTTP_ACCEPT_LANGUAGE="et")
    client.force_login(pseudo_user)
    pseudo_response = client.get(ME_URL)

    assert response.status_code == 200
    assert response.json() == {"is_authenticated": False, "language": "et", "user": None}
    assert "csrftoken" in response.cookies
    assert "no-cache" in response["Cache-Control"]
    assert pseudo_response.json()["user"] is None


@pytest.mark.django_db
def test_v2_me_returns_registered_user_with_permissions_and_settings() -> None:
    user = _csv_uploader("v2_me")
    profile = user.profile
    profile.display_name = "Me Myself"
    profile.preferred_language = "en"
    profile.save()

    data = _client_for(user).get(ME_URL).json()

    assert data["is_authenticated"] is True
    assert data["user"] == {
        "id": user.id,
        "display_name": "Me Myself",
        "profile_url": f"/user/{user.id}/",
        "permissions": {"is_staff": False, "is_superuser": False, "can_import_csv": True},
        "settings": {
            "preferred_language": "en",
            "newsletter_consent": None,
            "wikimedia_commons_rephoto_upload_consent": None,
        },
    }
    assert _client_for(_make_user("v2_me_plain")).get(ME_URL).json()["user"]["permissions"][
        "can_import_csv"
    ] is False
