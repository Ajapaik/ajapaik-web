from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.generics import ListAPIView
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.comments.serializers import (
    CommentSerializer,
    CommentTextSerializer,
    CommentThreadSerializer,
    NewCommentSerializer,
)
from ajapaik.ajapaik.api_v2.permissions import IsRegisteredUserOrReadOnly
from ajapaik.ajapaik.models import MyXtdComment, Photo
from ajapaik.ajapaik_comments.services import (
    InvalidReplyTarget,
    NotCommentAuthor,
    add_comment,
    edit_comment,
    get_comment,
    get_photo_comment_threads,
    remove_comment,
)


def _get_photo(photo_id: int) -> Photo:
    photo = Photo.objects.filter(pk=photo_id).first()
    if photo is None:
        raise NotFound
    return photo


class PhotoCommentListView(V2APIMixin, ListAPIView):
    """Comment threads of a photo, oldest first. Anyone may read; registered users may comment."""

    permission_classes = [IsRegisteredUserOrReadOnly]
    serializer_class = CommentThreadSerializer
    pagination_class = LimitOffsetPagination

    def get_queryset(self) -> list[MyXtdComment]:
        return get_photo_comment_threads(_get_photo(self.kwargs["photo_id"]))

    @extend_schema(request=NewCommentSerializer, responses={201: CommentSerializer})
    def post(self, request: Request, photo_id: int) -> Response:
        photo = _get_photo(photo_id)
        serializer = NewCommentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reply_to_id = serializer.validated_data["reply_to"]
        reply_to = get_comment(reply_to_id) if reply_to_id is not None else None
        try:
            if reply_to_id is not None and reply_to is None:
                raise InvalidReplyTarget
            comment = add_comment(
                request.user,
                photo,
                serializer.validated_data["text"],
                reply_to=reply_to,
                ip_address=request.META.get("REMOTE_ADDR"),
            )
        except InvalidReplyTarget as exc:
            raise ValidationError(
                {"reply_to": [_("You can only reply to a top-level comment of this photo.")]}
            ) from exc
        return Response(CommentSerializer(comment).data, status=status.HTTP_201_CREATED)


class CommentDetailView(V2APIMixin, APIView):
    """The current user's own comment: PATCH edits its text, DELETE removes it with its replies."""

    @staticmethod
    def _get_comment(comment_id: int) -> MyXtdComment:
        comment = get_comment(comment_id)
        if comment is None:
            raise NotFound
        return comment

    @extend_schema(request=CommentTextSerializer, responses=CommentSerializer)
    def patch(self, request: Request, comment_id: int) -> Response:
        comment = self._get_comment(comment_id)
        serializer = CommentTextSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            edit_comment(request.user, comment, serializer.validated_data["text"])
        except NotCommentAuthor as exc:
            raise PermissionDenied(_("You can only change your own comments.")) from exc
        return Response(CommentSerializer(comment).data)

    @extend_schema(request=None, responses={204: None})
    def delete(self, request: Request, comment_id: int) -> Response:
        comment = self._get_comment(comment_id)
        try:
            remove_comment(request.user, comment)
        except NotCommentAuthor as exc:
            raise PermissionDenied(_("You can only change your own comments.")) from exc
        return Response(status=status.HTTP_204_NO_CONTENT)
