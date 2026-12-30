import datetime
from typing import Any

import pytest
from django.contrib.auth.models import User
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.utils.crypto import get_random_string
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import Album, AlbumPhoto, GeoTag, Licence, Photo, PhotoLike, Source
from ajapaik.ajapaik_face_recognition.models import FaceRecognitionRectangle


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo(**fields: Any) -> Photo:
    photo = Photo(**fields)
    photo.light_save()
    return photo


def _make_album(name: str, atype: int, **fields: Any) -> Album:
    album = Album(name=name, atype=atype, **fields)
    album.light_save()
    return album


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_login(user)
    return client


def _photo_url(photo: Photo) -> str:
    return f"/api/v2/photos/{photo.id}/"


@pytest.mark.django_db
def test_v2_photo_detail_groups_photo_fields_into_work_item_and_media() -> None:
    uploader = _make_user("v2_photo_uploader")
    source = Source.objects.create(name="ERM", description="Estonian National Museum")
    licence = Licence.objects.create(name="CC BY 4.0", url="https://creativecommons.org/licenses/by/4.0/")
    photo = _make_photo(
        title="Town hall square",
        description="Market day",
        author="J. Riet",
        date=timezone.make_aware(datetime.datetime(1938, 6, 1)),
        date_text="1938",
        lat=58.38,
        lon=26.72,
        azimuth=0,
        scene=Photo.EXTERIOR,
        source=source,
        source_key="ERM Fk 123",
        source_url="https://www.muis.ee/museaalview/1",
        licence=licence,
        muis_title="Raekoja plats",
        user=uploader.profile,
        width=2000,
        height=1500,
        rotated=90,
        geotag_count=4,
    )
    back = _make_photo(description="Back side", front_of=photo)
    photo.back_of = back
    photo.light_save()
    rephoto = _make_photo(rephoto_of=photo)
    curated = _make_album("Tartu", Album.CURATED)
    private = _make_album("Private", Album.CURATED, is_public=False)
    auto = _make_album("Import", Album.AUTO)
    person = _make_album("Jaan Tõnisson", Album.PERSON)
    for album in (curated, private, auto):
        AlbumPhoto.objects.create(album=album, photo=photo)
    FaceRecognitionRectangle.objects.create(photo=photo, subject_consensus=person, coordinates="[1, 2, 3, 4]")
    FaceRecognitionRectangle.objects.create(
        photo=photo, subject_ai_suggestion=person, coordinates="[5, 6, 7, 8]"
    )

    response = APIClient().get(_photo_url(photo))

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == photo.id
    assert data["canonical_url"] == photo.absolute_url
    assert data["work"] == {
        "title": "Town hall square",
        "display_text": "Town hall square",
        "description": "Market day",
        "description_original_language": None,
        "author": {"name": "J. Riet", "is_uploader": False},
        "dating": {"text": "1938", "date": "1938-06-01"},
        "location": {
            "lat": 58.38,
            "lon": 26.72,
            "azimuth": 0.0,
            "address": None,
            "confidence": 0.0,
            "azimuth_confidence": 0.0,
        },
        "scene": "exterior",
        "viewpoint_elevation": None,
        "keywords": None,
        "people": [{"id": person.id, "name": "Jaan Tõnisson"}],
    }
    assert data["item"]["source"] == {"id": source.id, "name": "ERM", "description": "Estonian National Museum"}
    assert data["item"]["source_key"] == "ERM Fk 123"
    assert data["item"]["licence"]["name"] == "CC BY 4.0"
    assert data["item"]["source_texts"]["title"] == "Raekoja plats"
    assert data["item"]["reverse_side"] == {"id": back.id, "canonical_url": back.absolute_url}
    assert data["item"]["video"] is None
    assert data["media"] == {
        "iiif_service_url": f"/iiif/3/{photo.id}",
        "version": "f0i0r90",
        "width": 2000,
        "height": 1500,
        "aspect_ratio": pytest.approx(4 / 3),
    }
    assert data["uploader"]["id"] == uploader.id
    assert data["albums"] == [{"id": curated.id, "name": "Tartu", "type": "curated"}]
    assert data["stats"]["geotag_count"] == 4
    assert data["viewer"] is None
    assert APIClient().get(_photo_url(rephoto)).status_code == 404
    assert APIClient().get(f"/api/v2/photos/{photo.id + 1000}/").status_code == 404


@pytest.mark.django_db
def test_v2_photo_detail_reports_the_viewers_likes_and_geotags() -> None:
    viewer = _make_user("v2_photo_viewer")
    photo = _make_photo(description="Liked")
    PhotoLike.objects.create(photo=photo, profile=viewer.profile, level=2)
    GeoTag.objects.create(
        photo=photo, user=viewer.profile, lat=58.0, lon=26.0, type=GeoTag.MAP, trustworthiness=0.5
    )
    client = _client_for(viewer)

    with CaptureQueriesContext(connection) as queries:
        data = client.get(_photo_url(photo)).json()

    assert data["viewer"] == {"liked": False, "loved": True, "has_geotagged": True}
    assert data["work"]["title"] is None
    assert data["work"]["display_text"] == "Liked"
    assert data["item"]["source"] is None
    assert data["media"]["aspect_ratio"] is None
    assert len(queries) < 15


@pytest.mark.django_db
def test_v2_photo_rephotos_are_paginated_oldest_first() -> None:
    rephotographer = _make_user("v2_rephotographer")
    photo = _make_photo(description="Original", width=400, height=300)
    first = _make_photo(rephoto_of=photo, user=rephotographer.profile, lat=58.1, cam_yaw=0.5, width=800)
    second = _make_photo(rephoto_of=photo)

    response = APIClient().get(f"/api/v2/photos/{photo.id}/rephotos/")
    page = APIClient().get(f"/api/v2/photos/{photo.id}/rephotos/?limit=1&offset=1").json()

    assert response.status_code == 200
    data = response.json()
    assert data["count"] == 2
    assert [rephoto["id"] for rephoto in data["results"]] == [first.id, second.id]
    assert data["results"][0]["author"]["id"] == rephotographer.id
    assert data["results"][0]["camera"]["lat"] == 58.1
    assert data["results"][0]["camera"]["yaw"] == 0.5
    assert data["results"][0]["media"]["iiif_service_url"] == f"/iiif/3/{first.id}"
    assert data["results"][1]["author"] is None
    assert [rephoto["id"] for rephoto in page["results"]] == [second.id]
    assert APIClient().get(f"/api/v2/photos/{first.id}/rephotos/").status_code == 404
