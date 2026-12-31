import datetime
from typing import Any

import pytest
from django.contrib.auth.models import User
from django.core.management import call_command
from django.utils import timezone
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import Album, AlbumPhoto, Photo, Points, Profile

LEADERBOARD_URL = "/api/v2/leaderboard/"


def _make_user(username: str, named: bool = True, **scores: int) -> User:
    user = User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )
    names = {"first_name": "First", "last_name": username} if named else {}
    Profile.objects.filter(pk=user.id).update(**names, **scores)
    user.profile.refresh_from_db()
    return user


def _make_photo(**fields: Any) -> Photo:
    photo = Photo(**fields)
    photo.light_save()
    return photo


def _add_points(user: User, points: int, minutes_ago: int = 0, **fields: Any) -> Points:
    return Points.objects.create(
        user=user.profile,
        action=fields.pop("action", Points.GEOTAG),
        points=points,
        created=timezone.now() - datetime.timedelta(minutes=minutes_ago),
        **fields,
    )


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_login(user)
    return client


@pytest.mark.django_db
def test_recalculate_recent_activity_scores_sums_points_after_the_oldest_recent_action() -> None:
    active = _make_user("recent_active")
    oldest = _make_user("recent_oldest")
    stale = _make_user("recent_stale", score_recent_activity=7)
    _add_points(oldest, 100, minutes_ago=30)
    _add_points(active, 10, minutes_ago=20)
    _add_points(active, 5, minutes_ago=10)

    call_command("recalculate_recent_activity_scores")

    scores = dict(
        Profile.objects.filter(pk__in=[active.id, oldest.id, stale.id]).values_list("pk", "score_recent_activity")
    )
    # Legacy cut-off: points newer than the oldest of the latest actions, so the oldest action itself is left out.
    assert scores == {active.id: 15, oldest.id: 0, stale.id: 0}


@pytest.mark.django_db
def test_v2_leaderboard_lists_named_users_by_recent_or_all_time_score() -> None:
    first = _make_user("lb_first", score_recent_activity=30, score=10)
    second = _make_user("lb_second", score_recent_activity=20, score=50)
    _make_user("lb_unnamed", named=False, score_recent_activity=40, score=40)
    _make_user("lb_zero", score_recent_activity=0, score=0)
    viewer = _make_user("lb_viewer", named=False, score_recent_activity=25, score=5)

    recent = APIClient().get(LEADERBOARD_URL).json()
    all_time = _client_for(viewer).get(LEADERBOARD_URL, {"period": "all_time"}).json()
    as_viewer = _client_for(viewer).get(LEADERBOARD_URL, {"limit": 1}).json()

    assert recent["me"] is None
    assert [(e["position"], e["score"], e["user"]["id"]) for e in recent["results"]] == [
        (1, 30, first.id),
        (2, 20, second.id),
    ]
    assert recent["results"][0]["user"] == {
        "id": first.id,
        "display_name": first.profile.get_display_name,
        "profile_url": first.profile.get_profile_url,
    }
    assert [(e["score"], e["user"]["id"]) for e in all_time["results"]] == [(50, second.id), (10, first.id)]
    assert all_time["me"] == {"position": 3, "score": 5}
    assert [e["user"]["id"] for e in as_viewer["results"]] == [first.id]
    assert as_viewer["me"] == {"position": 2, "score": 25}
    invalid = APIClient().get(LEADERBOARD_URL, {"period": "weekly", "limit": 51})
    assert (invalid.status_code, set(invalid.json())) == (400, {"period", "limit"})


@pytest.mark.django_db
def test_v2_album_leaderboard_sums_points_for_album_photos_and_their_rephotos() -> None:
    geotagger = _make_user("album_lb_geotagger")
    rephotographer = _make_user("album_lb_rephotographer", named=False)
    curator = _make_user("album_lb_curator")
    viewer = _make_user("album_lb_viewer")
    album = Album.objects.create(name="Tartu", atype=Album.CURATED)
    other_album = Album.objects.create(name="Elsewhere", atype=Album.CURATED)
    photo = _make_photo(description="In album")
    rephoto = _make_photo(rephoto_of=photo)
    outside = _make_photo(description="Outside")
    AlbumPhoto.objects.create(album=album, photo=photo)
    _add_points(geotagger, 20, photo=photo)
    _add_points(geotagger, 30, photo=outside)
    _add_points(rephotographer, 50, photo=rephoto, action=Points.REPHOTO)
    _add_points(curator, 0, photo=photo, album=album, action=Points.PHOTO_RECURATION)
    _add_points(curator, 15, photo=photo, album=album, action=Points.PHOTO_RECURATION)
    _add_points(curator, -5, photo=photo, album=other_album, action=Points.PHOTO_RECURATION)

    response = _client_for(viewer).get(f"/api/v2/albums/{album.id}/leaderboard/")

    assert response.status_code == 200
    body = response.json()
    assert body["album"] == {"id": album.id, "name": "Tartu"}
    assert [(e["position"], e["score"], e["user"]["id"]) for e in body["results"]] == [
        (1, 50, rephotographer.id),
        (2, 20, geotagger.id),
        (3, 15, curator.id),
    ]
    assert body["me"] == {"position": 4, "score": 0}
    assert APIClient().get(f"/api/v2/albums/{album.id}/leaderboard/").json()["me"] is None


@pytest.mark.django_db
def test_v2_album_leaderboard_is_only_for_public_albums() -> None:
    private = Album.objects.create(name="Private", atype=Album.CURATED, is_public=False)

    assert APIClient().get(f"/api/v2/albums/{private.id}/leaderboard/").status_code == 404
    assert APIClient().get("/api/v2/albums/0/leaderboard/").status_code == 404
