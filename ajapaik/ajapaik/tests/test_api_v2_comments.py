from typing import Any

import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.contrib.sites.models import Site
from django.test import RequestFactory
from django.utils import timezone
from django.utils.crypto import get_random_string
from django_comments.models import CommentFlag
from django_comments_xtd.models import DISLIKEDIT_FLAG, LIKEDIT_FLAG
from rest_framework.test import APIClient

from ajapaik.ajapaik.models import MyXtdComment, Photo
from ajapaik.ajapaik_comments import views as comment_views


@pytest.fixture(autouse=True)
def _site(db: Any) -> None:
    Site.objects.get_or_create(id=settings.SITE_ID, defaults={"domain": "ajapaik.ee", "name": "Ajapaik"})


def _make_user(username: str) -> User:
    return User.objects.create_user(
        username=username, email=f"{username}@example.com", password=get_random_string(16)
    )


def _make_photo(**fields: Any) -> Photo:
    photo = Photo(**fields)
    photo.light_save()
    return photo


def _make_comment(photo: Photo, user: User | None, text: str, reply_to: MyXtdComment | None = None) -> MyXtdComment:
    comment = MyXtdComment(
        content_type=ContentType.objects.get_for_model(Photo),
        object_pk=str(photo.pk),
        site_id=settings.SITE_ID,
        user=user,
        user_name=user.username if user else "Facebook user",
        comment=text,
        submit_date=timezone.now(),
        parent_id=reply_to.pk if reply_to else 0,
    )
    comment.save()
    return comment


def _client_for(user: User) -> APIClient:
    client = APIClient()
    client.force_login(user)
    return client


def _comments_url(photo: Photo) -> str:
    return f"/api/v2/photos/{photo.id}/comments/"


def _comment_url(comment: MyXtdComment) -> str:
    return f"/api/v2/comments/{comment.id}/"


@pytest.mark.django_db
def test_legacy_delete_comment_removes_own_comment_with_replies() -> None:
    author = _make_user("legacy_comment_author")
    other = _make_user("legacy_comment_other")
    photo = _make_photo(description="Commented")
    comment = _make_comment(photo, author, "Top")
    reply = _make_comment(photo, other, "Reply", reply_to=comment)
    others_comment = _make_comment(photo, other, "Other")

    for user, target in ((other, comment), (author, comment)):
        request = RequestFactory().post("/comments/delete-one/", {"comment_id": target.id})
        request.user = user
        assert comment_views.DeleteComment.as_view()(request).status_code == 200

    removed = set(MyXtdComment.objects.filter(is_removed=True).values_list("id", flat=True))
    assert removed == {comment.id, reply.id}
    assert set(
        CommentFlag.objects.filter(user=author, flag=CommentFlag.MODERATOR_DELETION).values_list(
            "comment_id", flat=True
        )
    ) == {comment.id, reply.id}
    photo.refresh_from_db()
    assert photo.comment_count == 1
    assert not MyXtdComment.objects.get(pk=others_comment.pk).is_removed


@pytest.mark.django_db
def test_v2_photo_comments_lists_threads_oldest_first() -> None:
    author = _make_user("v2_comment_author")
    replier = _make_user("v2_comment_replier")
    photo = _make_photo(description="Commented")
    first = _make_comment(photo, author, "First")
    imported = _make_comment(photo, None, "Imported")
    reply = _make_comment(photo, replier, "Reply", reply_to=first)
    removed = _make_comment(photo, replier, "Removed")
    MyXtdComment.objects.filter(pk=removed.pk).update(is_removed=True)
    _make_comment(_make_photo(description="Other photo"), author, "Elsewhere")
    CommentFlag.objects.create(comment=first, user=replier, flag=LIKEDIT_FLAG)
    CommentFlag.objects.create(comment=first, user=author, flag=LIKEDIT_FLAG)
    CommentFlag.objects.create(comment=reply, user=author, flag=DISLIKEDIT_FLAG)

    response = APIClient().get(_comments_url(photo))

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    first_data, imported_data = body["results"]
    assert {key: first_data[key] for key in ("id", "text", "author", "reactions")} == {
        "id": first.id,
        "text": "First",
        "author": {
            "id": author.id,
            "display_name": author.profile.get_display_name,
            "profile_url": author.profile.get_profile_url,
        },
        "reactions": {"likes": 2, "dislikes": 0, "mine": None},
    }
    assert [(r["id"], r["reactions"], "replies" in r) for r in first_data["replies"]] == [
        (reply.id, {"likes": 0, "dislikes": 1, "mine": None}, False)
    ]
    as_author = _client_for(author).get(_comments_url(photo)).json()["results"][0]
    assert (as_author["reactions"]["mine"], as_author["replies"][0]["reactions"]["mine"]) == ("like", "dislike")
    assert imported_data["id"] == imported.id
    assert imported_data["author"] == {"id": None, "display_name": "Facebook user", "profile_url": None}
    assert imported_data["replies"] == []
    assert APIClient().get("/api/v2/photos/0/comments/").status_code == 404


@pytest.mark.django_db
def test_v2_add_comment_and_reply() -> None:
    user = _make_user("v2_commenter")
    photo = _make_photo(description="Commented")
    client = _client_for(user)

    response = client.post(_comments_url(photo), {"text": "See https://ajapaik.ee"}, format="json")

    assert response.status_code == 201
    comment = MyXtdComment.objects.get(pk=response.json()["id"])
    assert response.json()["text"] == "See [https://ajapaik.ee](https://ajapaik.ee)"
    assert (comment.user_id, comment.object_pk, comment.parent_id, comment.thread_id, comment.level) == (
        user.id,
        str(photo.id),
        comment.id,
        comment.id,
        0,
    )
    reply = client.post(_comments_url(photo), {"text": "Reply", "reply_to": comment.id}, format="json")
    assert reply.status_code == 201
    reply_comment = MyXtdComment.objects.get(pk=reply.json()["id"])
    assert (reply_comment.parent_id, reply_comment.thread_id, reply_comment.level) == (comment.id, comment.id, 1)
    photo.refresh_from_db()
    assert photo.comment_count == 2


@pytest.mark.django_db
def test_v2_add_comment_validates_input_and_reply_target() -> None:
    user = _make_user("v2_invalid_commenter")
    photo = _make_photo(description="Commented")
    other_photo = _make_photo(description="Other")
    comment = _make_comment(photo, user, "Top")
    reply = _make_comment(photo, user, "Reply", reply_to=comment)
    elsewhere = _make_comment(other_photo, user, "Elsewhere")
    client = _client_for(user)

    assert APIClient().post(_comments_url(photo), {"text": "Hi"}, format="json").status_code == 401
    assert set(client.post(_comments_url(photo), {"text": ""}, format="json").json()) == {"text"}
    for target in (reply.id, elsewhere.id, 0):
        response = client.post(_comments_url(photo), {"text": "Hi", "reply_to": target}, format="json")
        assert (response.status_code, set(response.json())) == (400, {"reply_to"})
    assert MyXtdComment.objects.count() == 3


@pytest.mark.django_db
def test_v2_edit_comment_only_own() -> None:
    author = _make_user("v2_comment_editor")
    other = _make_user("v2_comment_other_editor")
    photo = _make_photo(description="Commented")
    comment = _make_comment(photo, author, "Old")

    forbidden = _client_for(other).patch(_comment_url(comment), {"text": "Hacked"}, format="json")
    edited = _client_for(author).patch(_comment_url(comment), {"text": "New"}, format="json")

    assert forbidden.status_code == 403
    assert (edited.status_code, edited.json()["text"]) == (200, "New")
    assert MyXtdComment.objects.get(pk=comment.pk).comment == "New"


@pytest.mark.django_db
def test_v2_delete_comment_removes_own_comment_with_replies() -> None:
    author = _make_user("v2_comment_remover")
    other = _make_user("v2_comment_other_remover")
    photo = _make_photo(description="Commented")
    comment = _make_comment(photo, author, "Top")
    reply = _make_comment(photo, other, "Reply", reply_to=comment)

    assert _client_for(other).delete(_comment_url(comment)).status_code == 403
    assert _client_for(author).delete(_comment_url(comment)).status_code == 204
    assert set(MyXtdComment.objects.filter(is_removed=True).values_list("id", flat=True)) == {comment.id, reply.id}
    assert _client_for(author).delete(_comment_url(comment)).status_code == 404
    assert _client_for(author).patch(_comment_url(comment), {"text": "Back"}, format="json").status_code == 404
    photo.refresh_from_db()
    assert photo.comment_count == 0


@pytest.mark.django_db
def test_v2_comment_reaction_sets_replaces_and_removes_the_users_reaction() -> None:
    user = _make_user("v2_comment_reactor")
    other = _make_user("v2_comment_other_reactor")
    comment = _make_comment(_make_photo(description="Commented"), other, "Nice")
    CommentFlag.objects.create(comment=comment, user=other, flag=LIKEDIT_FLAG)
    client = _client_for(user)
    url = f"{_comment_url(comment)}reaction/"

    liked = client.put(url, {"reaction": "like"}, format="json")
    liked_again = client.put(url, {"reaction": "like"}, format="json")
    disliked = client.put(url, {"reaction": "dislike"}, format="json")
    removed = client.delete(url)

    assert liked.json() == liked_again.json() == {"likes": 2, "dislikes": 0, "mine": "like"}
    assert disliked.json() == {"likes": 1, "dislikes": 1, "mine": "dislike"}
    assert removed.json() == {"likes": 1, "dislikes": 0, "mine": None}
    assert client.put(url, {"reaction": "love"}, format="json").status_code == 400
    assert APIClient().put(url, {"reaction": "like"}, format="json").status_code == 401
    assert client.put("/api/v2/comments/0/reaction/", {"reaction": "like"}, format="json").status_code == 404
