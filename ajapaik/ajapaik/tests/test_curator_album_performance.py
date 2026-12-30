import json
from io import StringIO
from typing import Any, Callable
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory
from django.http import HttpRequest
from django.utils.crypto import get_random_string
from django.utils.translation import override

from ajapaik.ajapaik.autocomplete_views import ParentAlbumAutocomplete
from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo, Profile
from ajapaik.ajapaik.views import upload_photo_selection
from ajapaik.ajapaik_curator import views as curator_views


def _make_user(username: str = "curator_tester") -> User:
    return User.objects.create_user(
        username=username,
        email=f"{username}@example.com",
        password=get_random_string(16),
    )


def _make_album(
    profile: Profile,
    name: str = "Test album",
    atype: int = Album.CURATED,
    **kwargs: Any,
) -> Album:
    album = Album(
        name=name,
        profile=profile,
        atype=atype,
        is_public=kwargs.pop("is_public", True),
        open=kwargs.pop("open", False),
        **kwargs,
    )
    album.light_save()
    return album


def _make_photo(description: str = "Test photo") -> Photo:
    photo = Photo(description=description)
    photo.light_save()
    return photo


def _attach_user(request: HttpRequest, user: User) -> HttpRequest:
    request.user = user
    request.get_user = lambda: user
    return request


@pytest.mark.django_db
def test_curator_update_my_album_persists_translated_name_without_recalculating() -> None:
    user = _make_user("curator_translate")
    album = _make_album(user.profile, name="Vana nimi")
    rf = RequestFactory()

    with (
        override("en"),
        patch.object(Album, "set_calculated_fields") as mock_recalc,
        patch("ajapaik.ajapaik_curator.services.update_album_search_index") as mock_idx,
    ):
        req = _attach_user(
            rf.post(
                "/curator/update-my-album/",
                {
                    "album_id": album.id,
                    "name": "New English Name",
                    "description": "Updated description",
                    "open": "on",
                    "is_public": "on",
                    "areaLat": "59.437",
                    "areaLng": "24.7536",
                },
            ),
            user,
        )
        resp = curator_views.curator_update_my_album(req)

    assert resp.status_code == 200
    payload = json.loads(resp.content)
    assert payload["status"] == "OK"
    assert payload["name"] == "New English Name"
    assert payload["parent_changed"] is False
    mock_recalc.assert_not_called()
    mock_idx.assert_called_once()

    album.refresh_from_db()
    with override("en"):
        assert album.name == "New English Name"
    assert album.description == "Updated description"
    assert album.open is True
    assert album.is_public is True
    assert album.geography is not None


@pytest.mark.django_db
def test_curator_update_my_album_syncs_parent_counts_when_parent_changes() -> None:
    user = _make_user("curator_parent")
    old_parent = _make_album(user.profile, name="Old parent", is_public=True)
    new_parent = _make_album(user.profile, name="New parent", is_public=True)
    child = _make_album(user.profile, name="Child", subalbum_of=old_parent)
    photo = _make_photo()
    AlbumPhoto.objects.create(photo=photo, album=child, profile=user.profile)
    old_parent.set_calculated_fields()
    old_parent.light_save()
    assert old_parent.photo_count_with_subalbums == 1
    assert new_parent.photo_count_with_subalbums == 0

    rf = RequestFactory()
    with patch("ajapaik.ajapaik_curator.services.update_album_search_index"):
        req = _attach_user(
            rf.post(
                "/curator/update-my-album/",
                {
                    "album_id": child.id,
                    "name": "Child moved",
                    "description": "",
                    "is_public": "on",
                    "parent_album_id": new_parent.id,
                },
            ),
            user,
        )
        resp = curator_views.curator_update_my_album(req)

    assert resp.status_code == 200
    old_parent.refresh_from_db()
    new_parent.refresh_from_db()
    assert old_parent.photo_count_with_subalbums == 0
    assert new_parent.photo_count_with_subalbums == 1
    assert json.loads(resp.content)["parent_changed"] is True


@pytest.mark.django_db
def test_album_sync_parent_calculated_fields_for_refreshes_parent_counts() -> None:
    user = _make_user("curator_parent_sync")
    parent = _make_album(user.profile, name="Parent")
    child = _make_album(user.profile, name="Child", subalbum_of=parent)
    photo = _make_photo()
    AlbumPhoto.objects.create(photo=photo, album=child, profile=user.profile)

    child.set_calculated_fields()
    child.light_save()
    parent.refresh_from_db()
    assert parent.photo_count_with_subalbums == 0

    Album.sync_parent_calculated_fields_for([child])

    parent.refresh_from_db()
    assert parent.photo_count_with_subalbums == 1


@pytest.mark.django_db
def test_curator_update_my_album_invalid_form_returns_500_without_keyerror() -> None:
    user = _make_user("curator_invalid")
    rf = RequestFactory()
    req = _attach_user(rf.post("/curator/update-my-album/", {}), user)
    resp = curator_views.curator_update_my_album(req)
    assert resp.status_code == 500


@pytest.mark.django_db
def test_curator_lists_avoid_n_plus_one_queries(
    django_assert_num_queries: Callable[..., Any],
) -> None:
    user = _make_user("curator_n1")
    for idx in range(5):
        _make_album(user.profile, name=f"Curated {idx}", atype=Album.CURATED)
        auto_album = _make_album(user.profile, name=f"Import {idx}", atype=Album.AUTO)
        photo = _make_photo(f"Photo {idx}")
        AlbumPhoto.objects.create(photo=photo, album=auto_album, profile=user.profile)

    rf = RequestFactory()
    with override("en"):
        req_albums = _attach_user(rf.get("/curator/my-albums/"), user)
        with django_assert_num_queries(1):
            resp_albums = curator_views.curator_my_album_list(req_albums)
        assert resp_albums.status_code == 200
        assert len(json.loads(resp_albums.content)) == 5

        req_imports = _attach_user(rf.get("/curator/my-imports/"), user)
        with django_assert_num_queries(1):
            resp_imports = curator_views.curator_import_list(req_imports)
        assert resp_imports.status_code == 200
        imports_data = json.loads(resp_imports.content)
        assert len(imports_data) == 5
        assert all(item["photo_count"] == 1 for item in imports_data)


@pytest.mark.django_db
def test_parent_album_autocomplete_limits_to_50_and_escapes_html() -> None:
    user = _make_user("curator_ac")
    for idx in range(55):
        _make_album(user.profile, name=f"Album {idx}", is_public=True)
    _make_album(user.profile, name="<script>alert(1)</script>", is_public=True)

    rf = RequestFactory()
    req = _attach_user(rf.get("/autocomplete/parent-album/"), user)
    view = ParentAlbumAutocomplete()
    view.request = req
    resp = view.get(req)
    html = resp.content.decode("utf-8")

    assert resp.status_code == 200
    assert html.count("<span data-value=") == 50
    assert "<script>" not in html
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html


@pytest.mark.django_db
def test_legacy_curator_selectable_albums_lists_albums_by_name() -> None:
    user = _make_user("curator_selectable")
    other = _make_user("curator_selectable_other")
    own_private = _make_album(user.profile, name="A own private", is_public=False)
    others_open = _make_album(other.profile, name="B others open", is_public=False, open=True)
    _make_album(other.profile, name="C others private", is_public=False)
    _make_album(user.profile, name="D own import", atype=Album.AUTO)

    req = _attach_user(RequestFactory().get("/curator/selectable-albums/"), user)
    resp = curator_views.curator_selectable_albums(req)

    assert [item["id"] for item in json.loads(resp.content)] == [own_private.id, others_open.id]


def test_legacy_curator_search_passes_form_values_to_shared_search() -> None:
    req = RequestFactory().post(
        "/curator/search/", {"fullSearch": "tallinn", "useFinna": "on", "driverPage": "3"}
    )
    with patch.object(curator_views, "run_curator_search", return_value='{"result": {}}') as search:
        resp = curator_views.curator_search(req)

    assert json.loads(resp.content) == {"result": {}}
    params = search.call_args.args[0]
    assert (params.full_search, params.use_finna, params.use_flickr, params.driver_page) == (
        "tallinn",
        True,
        False,
        3,
    )
    # Unchecked checkboxes are absent from the form post, so the legacy search keeps them off.
    assert params.filter_existing is False


@pytest.mark.django_db
def test_set_calculated_fields_for_albums_single_and_missing() -> None:
    user = _make_user("curator_cmd")
    album = _make_album(user.profile, name="Recalc target")
    photo = _make_photo()
    AlbumPhoto.objects.create(photo=photo, album=album, profile=user.profile)

    out = StringIO()
    with patch.object(Album, "save", new=Album.light_save):
        call_command("set_calculated_fields_for_albums", album.id, stdout=out)

    album.refresh_from_db()
    assert album.photo_count_with_subalbums == 1
    assert f"Updated album {album.id}: 1 photos" in out.getvalue()

    with pytest.raises(CommandError):
        call_command("set_calculated_fields_for_albums", 999999999)


@pytest.mark.django_db
def test_upload_photo_selection_returns_only_curated_albums() -> None:
    user = _make_user("curator_sel")
    curated = _make_album(user.profile, name="Curated Album", atype=Album.CURATED)
    auto_album = _make_album(user.profile, name="Auto Album", atype=Album.AUTO)
    photo = _make_photo()
    AlbumPhoto.objects.create(photo=photo, album=auto_album, profile=user.profile)

    rf = RequestFactory()
    with patch.object(Album, "save", new=Album.light_save):
        req = _attach_user(
            rf.post(
                "/photo/selection/upload/",
                {
                    "selection": json.dumps([photo.id]),
                    "albums": [str(curated.id)],
                },
            ),
            user,
        )
        resp = upload_photo_selection(req)

    assert resp.status_code == 200
    payload = json.loads(resp.content)
    returned_ids = [item["id"] for item in payload["albums"]]
    assert curated.id in returned_ids
    assert auto_album.id not in returned_ids
