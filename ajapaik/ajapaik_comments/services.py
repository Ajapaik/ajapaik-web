"""Photo comments, stored in django-comments-xtd models but without using xtd forms, views or templates.

TODO: Move comment data to our own models and remove the django-comments-xtd dependency.
"""

from dataclasses import dataclass

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Count, QuerySet
from django.utils import timezone
from django_comments.models import CommentFlag
from django_comments_xtd.models import DISLIKEDIT_FLAG, LIKEDIT_FLAG

from ajapaik.ajapaik.models import MyXtdComment, Photo
from ajapaik.ajapaik_comments.utils import get_comment_replies


class NotCommentAuthor(Exception):
    pass


class InvalidReplyTarget(Exception):
    pass


# Reactions are stored as xtd comment flags; a user has at most one reaction per comment.
REACTION_FLAGS = {"like": LIKEDIT_FLAG, "dislike": DISLIKEDIT_FLAG}
COMMENT_REACTIONS = list(REACTION_FLAGS)
_REACTIONS_BY_FLAG = {flag: reaction for reaction, flag in REACTION_FLAGS.items()}


@dataclass(frozen=True)
class RemovedComment:
    comment: MyXtdComment
    flag: CommentFlag
    flag_created: bool


def _photo_comments(photo: Photo) -> QuerySet[MyXtdComment]:
    return MyXtdComment.objects.filter(
        content_type=ContentType.objects.get_for_model(Photo),
        object_pk=str(photo.pk),
        is_removed=False,
    )


def attach_reactions(comments: list[MyXtdComment], user: User | None) -> None:
    """Set ``like_count_value``, ``dislike_count_value`` and the user's ``viewer_reaction`` on each comment."""
    ids = [comment.pk for comment in comments]
    flags = CommentFlag.objects.filter(comment_id__in=ids, flag__in=REACTION_FLAGS.values())
    counts = {
        (row["comment_id"], row["flag"]): row["count"]
        for row in flags.values("comment_id", "flag").annotate(count=Count("id"))
    }
    mine = dict(flags.filter(user=user).values_list("comment_id", "flag")) if user is not None else {}
    for comment in comments:
        comment.like_count_value = counts.get((comment.pk, LIKEDIT_FLAG), 0)
        comment.dislike_count_value = counts.get((comment.pk, DISLIKEDIT_FLAG), 0)
        comment.viewer_reaction = _REACTIONS_BY_FLAG.get(mine.get(comment.pk))


def get_photo_comment_threads(photo: Photo, user: User | None = None) -> list[MyXtdComment]:
    """Top-level comments of a photo that are not removed, oldest first, with reactions (see ``attach_reactions``).

    Each comment has its replies, oldest first, in a ``replies`` list.
    """
    comments = list(_photo_comments(photo).select_related("user__profile").order_by("submit_date", "id"))
    attach_reactions(comments, user)
    threads = {comment.pk: comment for comment in comments if comment.parent_id == comment.pk}
    for thread in threads.values():
        thread.replies = []
    for comment in comments:
        if comment.parent_id != comment.pk and comment.parent_id in threads:
            threads[comment.parent_id].replies.append(comment)
    return list(threads.values())


def get_comment(comment_id: int) -> MyXtdComment | None:
    """A comment that is not removed."""
    return MyXtdComment.objects.filter(pk=comment_id, is_removed=False).first()


def add_comment(
    user: User, photo: Photo, text: str, reply_to: MyXtdComment | None = None, ip_address: str | None = None
) -> MyXtdComment:
    """Add a comment to a photo. Replies are allowed only to top-level comments of the same photo."""
    if reply_to is not None and (
        reply_to.is_removed
        or reply_to.parent_id != reply_to.pk
        or reply_to.object_pk != str(photo.pk)
        or reply_to.content_type_id != ContentType.objects.get_for_model(Photo).id
    ):
        raise InvalidReplyTarget
    comment = MyXtdComment(
        content_type=ContentType.objects.get_for_model(Photo),
        object_pk=str(photo.pk),
        site_id=settings.SITE_ID,
        user=user,
        user_name=user.get_full_name() or user.get_username(),
        user_email=user.email,
        comment=text,
        submit_date=timezone.now(),
        ip_address=ip_address,
        is_public=True,
        is_removed=False,
        parent_id=reply_to.pk if reply_to is not None else 0,
    )
    comment.save()
    return comment


def edit_comment(user: User, comment: MyXtdComment, text: str) -> MyXtdComment:
    if comment.user_id != user.id:
        raise NotCommentAuthor
    comment.comment = text
    comment.save()
    return comment


@transaction.atomic
def remove_comment(user: User, comment: MyXtdComment) -> list[RemovedComment]:
    """Soft-delete the user's own comment and its replies, flagging each as a moderator deletion by the user."""
    if comment.user_id != user.id:
        raise NotCommentAuthor
    removed = []
    for each in [comment, *get_comment_replies(comment)]:
        flag, created = CommentFlag.objects.get_or_create(
            comment_id=each.pk, user=user, flag=CommentFlag.MODERATOR_DELETION
        )
        each.is_removed = True
        each.save()
        removed.append(RemovedComment(each, flag, created))
    return removed


@transaction.atomic
def set_comment_reaction(user: User, comment: MyXtdComment, reaction: str | None) -> None:
    """Set the user's reaction ("like" or "dislike") to a comment, replacing any previous one; None removes it."""
    CommentFlag.objects.filter(comment=comment, user=user, flag__in=REACTION_FLAGS.values()).delete()
    if reaction is not None:
        CommentFlag.objects.create(comment=comment, user=user, flag=REACTION_FLAGS[reaction])
