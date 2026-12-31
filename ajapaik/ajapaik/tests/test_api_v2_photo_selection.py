import json
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo, Points, Profile

LEGACY_URL = "/photo-selection/"
URL = "/api/v2/me/photo-selection/"
PHOTOS_URL = "/api/v2/me/photo-selection/photos/"
TARTU = {"sw_lat": 58.3, "sw_lon": 26.6, "ne_lat": 58.4, "ne_lon": 26.8}


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo(**fields: Any) -> Photo:
    photo = Photo(description="Town hall", **fields)
    photo.light_save()
    return photo


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_login(user)
    return client


def _make_album(profile: Profile, name: str, **fields: Any) -> Album:
    album = Album(name=name, profile=profile, atype=fields.pop("atype", Album.CURATED), **fields)
    album.light_save()
    return album


@pytest.fixture(autouse=True)
def _light_album_save() -> Any:
    with patch.object(Album, "save", new=Album.light_save), patch("ajapaik.ajapaik.models.connections"):
        yield


def _legacy_post(client: Client, data: dict[str, Any]) -> dict[str, Any]:
    return json.loads(client.post(LEGACY_URL, data).content)


@pytest.mark.django_db
def test_legacy_selection_toggles_adds_removes_and_clears() -> None:
    client = Client()
    client.force_login(_make_user("legacy_selector"))

    assert json.loads(client.get(LEGACY_URL).content) == {"photo_selection": [], "ts": 0}
    assert _legacy_post(client, {"photo_id": "5"})["photo_selection"] == [5]
    assert _legacy_post(client, {"photo_id": "5"})["photo_selection"] == []
    assert _legacy_post(client, {"selection": "[3, \"1\", \"x\"]", "action": "add"})["photo_selection"] == [1, 3]
    assert _legacy_post(client, {"selection": "[3, 4]"})["photo_selection"] == [1, 4]
    assert _legacy_post(client, {"photo_id": "4", "action": "remove"})["photo_selection"] == [1]
    response = _legacy_post(client, {"photo_id": "1", "action": "add"})
    assert response["photo_selection"] == [1]
    assert response["ts"] > 0
    assert client.session["photo_selection"] == [1]
    assert _legacy_post(client, {"clear": "1"})["photo_selection"] == []


@pytest.mark.django_db
def test_legacy_selection_reads_string_ids_from_older_sessions() -> None:
    client = Client()
    client.force_login(_make_user("legacy_old_session"))
    session = client.session
    session["photo_selection"] = ["7", "2", "bad"]
    session.save()

    assert json.loads(client.get(LEGACY_URL).content)["photo_selection"] == [2, 7]
    assert _legacy_post(client, {"photo_id": "3", "action": "add"})["photo_selection"] == [2, 3, 7]


@pytest.mark.django_db
def test_v2_selection_adds_removes_and_clears() -> None:
    first, second, third = (_make_photo() for _ in range(3))
    client = _client_for(_make_user("v2_selector"))

    assert client.get(URL).json() == {"photo_ids": [], "updated_at": None}
    response = client.patch(URL, {"add": [third.id, first.id, second.id]}, format="json")
    assert response.status_code == 200
    assert response.json()["photo_ids"] == [first.id, second.id, third.id]
    assert response.json()["updated_at"] is not None
    changed = client.patch(URL, {"add": [first.id], "remove": [first.id, second.id, 999999]}, format="json")
    assert changed.json()["photo_ids"] == [third.id]
    assert client.delete(URL).json()["photo_ids"] == []
    assert client.get(URL).json()["photo_ids"] == []


@pytest.mark.django_db
@pytest.mark.parametrize("payload", [{}, {"add": [], "remove": []}, {"add": [999999]}, {"remove": ["x"]}])
def test_v2_selection_rejects_invalid_changes(payload: dict[str, Any]) -> None:
    response = _client_for(_make_user("v2_bad_selector")).patch(URL, payload, format="json")

    assert response.status_code == 400


@pytest.mark.django_db
def test_v2_selection_is_for_registered_users_only() -> None:
    assert APIClient().get(URL).status_code == 401
    assert APIClient().patch(URL, {"add": [1]}, format="json").status_code == 401
    assert APIClient().get(PHOTOS_URL).status_code == 401


@pytest.mark.django_db
def test_v2_and_legacy_share_the_selection() -> None:
    legacy_photo, v2_photo = _make_photo(), _make_photo()
    client = _client_for(_make_user("shared_selector"))

    client.post(LEGACY_URL, {"photo_id": str(legacy_photo.id), "action": "add"})
    client.patch(URL, {"add": [v2_photo.id]}, format="json")

    assert client.get(URL).json()["photo_ids"] == [legacy_photo.id, v2_photo.id]
    assert json.loads(client.get(LEGACY_URL).content)["photo_selection"] == [legacy_photo.id, v2_photo.id]


@pytest.mark.django_db
def test_v2_selection_photos_lists_selected_photo_cards() -> None:
    first, second = _make_photo(), _make_photo()
    _make_photo()
    client = _client_for(_make_user("v2_selection_viewer"))
    client.patch(URL, {"add": [second.id, first.id]}, format="json")
    second.delete()

    response = client.get(PHOTOS_URL)

    assert response.status_code == 200
    assert [photo["id"] for photo in response.json()["results"]] == [first.id]
    assert response.json()["results"][0]["viewer"] == {"liked": False, "selected": True}


@pytest.mark.django_db
def test_v2_gallery_map_and_detail_show_whether_photos_are_selected() -> None:
    selected = _make_photo(lat=58.38, lon=26.72)
    other = _make_photo(lat=58.38, lon=26.72)
    client = _client_for(_make_user("v2_selected_viewer"))
    client.patch(URL, {"add": [selected.id]}, format="json")

    for response in (client.get("/api/v2/photos/"), client.get("/api/v2/map/photos/", TARTU)):
        viewers = {photo["id"]: photo["viewer"]["selected"] for photo in response.json()["results"]}
        assert viewers == {selected.id: True, other.id: False}
    assert client.get(f"/api/v2/photos/{selected.id}/").json()["viewer"]["selected"] is True
    assert client.get(f"/api/v2/photos/{other.id}/").json()["viewer"]["selected"] is False
    assert APIClient().get("/api/v2/photos/").json()["results"][0]["viewer"] is None


@pytest.mark.django_db
def test_legacy_upload_selection_links_photos_awards_points_and_sets_cover() -> None:
    user = _make_user("legacy_recurator")
    owner = _make_user("legacy_album_owner")
    first, second = _make_photo(), _make_photo()
    album = _make_album(user.profile, "Mine")
    open_album = _make_album(owner.profile, "Open", is_public=False, open=True)
    private_album = _make_album(owner.profile, "Not mine", is_public=False)
    AlbumPhoto.objects.create(album=album, photo=second, profile=user.profile, type=AlbumPhoto.CURATED)
    client = Client()
    client.force_login(user)

    response = json.loads(client.post(
        "/upload-selection/",
        {"selection": json.dumps([first.id, second.id]), "albums": [album.id, open_album.id, private_album.id]},
    ).content)

    assert response == {"ajapaik_facebook_link": response["ajapaik_facebook_link"], "error": False,
                        "message": "Recuration successful"}
    assert set(AlbumPhoto.objects.filter(album=album).values_list("photo_id", "type")) == {
        (first.id, AlbumPhoto.RECURATED), (second.id, AlbumPhoto.CURATED)
    }
    assert set(AlbumPhoto.objects.filter(album=open_album).values_list("photo_id", flat=True)) == {first.id, second.id}
    # Other users' private albums are skipped, as in v2.
    assert not AlbumPhoto.objects.filter(album=private_album).exists()
    assert sorted(Points.objects.filter(user=user.profile).values_list("album_id", "photo_id", "points")) == sorted(
        [(album.id, first.id, 30), (open_album.id, first.id, 30), (open_album.id, second.id, 30)]
    )
    album.refresh_from_db()
    open_album.refresh_from_db()
    assert (album.cover_photo_id, open_album.cover_photo_id) == (first.id, first.id)
    assert album.photo_count_with_subalbums == 2

    only_private = json.loads(client.post(
        "/upload-selection/", {"selection": json.dumps([first.id]), "albums": [private_album.id]}
    ).content)
    assert only_private["error"] == "Cannot upload to these albums"
    assert not AlbumPhoto.objects.filter(album=private_album).exists()


@pytest.mark.django_db
def test_legacy_upload_selection_of_one_photo_lists_its_curated_albums_and_rejects_bad_input() -> None:
    user = _make_user("legacy_single_recurator")
    photo = _make_photo()
    album = _make_album(user.profile, "Curated")
    auto_album = _make_album(user.profile, "Import", atype=Album.AUTO)
    client = Client()
    client.force_login(user)

    response = json.loads(client.post(
        "/upload-selection/", {"selection": json.dumps([photo.id]), "albums": [album.id, auto_album.id]}
    ).content)

    assert response["albums"] == [{"id": album.id, "name": "Curated"}]
    assert json.loads(client.post("/upload-selection/", {"albums": [album.id]}).content)["error"] == "Faulty data submitted"
    nothing = json.loads(client.post("/upload-selection/", {"selection": "[]", "albums": [999999]}).content)
    assert nothing["error"] == "Cannot upload to these albums"


ADDITIONS_URL = "/api/v2/album-photo-additions/"


@pytest.mark.django_db
def test_v2_album_photo_additions_link_photos_award_points_and_set_cover() -> None:
    user = _make_user("v2_recurator")
    owner = _make_user("v2_album_owner")
    first, second = _make_photo(), _make_photo()
    mine = _make_album(user.profile, "Mine", is_public=False)
    open_album = _make_album(owner.profile, "Open", is_public=False, open=True)
    AlbumPhoto.objects.create(album=mine, photo=second, profile=user.profile, type=AlbumPhoto.CURATED)

    response = _client_for(user).post(
        ADDITIONS_URL, {"album_ids": [mine.id, open_album.id], "photo_ids": [first.id, second.id]}, format="json"
    )

    assert response.status_code == 201
    assert response.json() == {
        "albums": [{"id": mine.id, "name": "Mine"}, {"id": open_album.id, "name": "Open"}],
        "added_count": 3,
        "points": 90,
    }
    assert set(AlbumPhoto.objects.filter(album=open_album).values_list("photo_id", "type")) == {
        (first.id, AlbumPhoto.RECURATED), (second.id, AlbumPhoto.RECURATED)
    }
    assert Points.objects.filter(user=user.profile, action=Points.PHOTO_RECURATION).count() == 3
    mine.refresh_from_db()
    open_album.refresh_from_db()
    assert (mine.cover_photo_id, open_album.cover_photo_id) == (first.id, first.id)
    assert mine.photo_count_with_subalbums == 2


@pytest.mark.django_db
def test_v2_album_photo_additions_only_to_albums_the_user_may_curate() -> None:
    user = _make_user("v2_limited_recurator")
    owner = _make_user("v2_private_owner")
    photo = _make_photo()
    private_album = _make_album(owner.profile, "Private", is_public=False)
    import_album = _make_album(user.profile, "Import", atype=Album.AUTO)
    client = _client_for(user)

    for album in (private_album, import_album):
        response = client.post(ADDITIONS_URL, {"album_ids": [album.id], "photo_ids": [photo.id]}, format="json")
        assert response.status_code == 400
        assert set(response.json()) == {"album_ids"}
    assert not AlbumPhoto.objects.exists()
    assert APIClient().post(ADDITIONS_URL, {"album_ids": [1], "photo_ids": [1]}, format="json").status_code == 401


@pytest.mark.django_db
@pytest.mark.parametrize("payload", [{}, {"album_ids": [], "photo_ids": [1]}, {"photo_ids": [999999]}])
def test_v2_album_photo_additions_reject_invalid_input(payload: dict[str, Any]) -> None:
    user = _make_user("v2_bad_recurator")
    album = _make_album(user.profile, "Mine")

    response = _client_for(user).post(ADDITIONS_URL, {"album_ids": [album.id], **payload}, format="json")

    assert response.status_code == 400
