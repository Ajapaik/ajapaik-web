"""Photo comments, stored in django-comments-xtd models but without using xtd forms, views or templates.

TODO: Move comment data to our own models and remove the django-comments-xtd dependency.
"""

from dataclasses import dataclass, field

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.contenttypes.models import ContentType
from django.db import transaction
from django.db.models import Count, Q, QuerySet
from django.utils import timezone
from django_comments.models import CommentFlag
from django_comments_xtd.models import DISLIKEDIT_FLAG, LIKEDIT_FLAG

from ajapaik.ajapaik.models import MyXtdComment, Photo
from ajapaik.ajapaik_comments.utils import get_comment_replies


class NotCommentAuthor(Exception):
    pass


class InvalidReplyTarget(Exception):
    pass


@dataclass(frozen=True)
class CommentThread:
    comment: MyXtdComment
    replies: list[MyXtdComment] = field(default_factory=list)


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


def get_photo_comment_threads(photo: Photo) -> list[CommentThread]:
    """Comments of a photo that are not removed, as threads of a top-level comment and its replies, oldest first."""
    comments = list(
        _photo_comments(photo)
        .select_related("user__profile")
        .annotate(
            like_count_value=Count("flags", filter=Q(flags__flag=LIKEDIT_FLAG)),
            dislike_count_value=Count("flags", filter=Q(flags__flag=DISLIKEDIT_FLAG)),
        )
        .order_by("submit_date", "id")
    )
    threads = {comment.pk: CommentThread(comment) for comment in comments if comment.parent_id == comment.pk}
    for comment in comments:
        thread = threads.get(comment.parent_id)
        if comment.parent_id != comment.pk and thread is not None:
            thread.replies.append(comment)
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
