from django_comments_xtd.conf.defaults import COMMENT_MAX_LENGTH
from rest_framework import serializers

from ajapaik.ajapaik.models import MyXtdComment


class CommentTextSerializer(serializers.Serializer):
    text = serializers.CharField(max_length=COMMENT_MAX_LENGTH, help_text="Markdown.")


class NewCommentSerializer(CommentTextSerializer):
    reply_to = serializers.IntegerField(
        required=False, allow_null=True, default=None, help_text="Id of the top-level comment to reply to."
    )


class CommentAuthorSerializer(serializers.Serializer):
    """The commenter. ``id`` and ``profile_url`` are null for comments imported without a user."""

    id = serializers.IntegerField(source="user_id", allow_null=True, read_only=True)
    display_name = serializers.SerializerMethodField()
    profile_url = serializers.SerializerMethodField()

    def get_display_name(self, comment: MyXtdComment) -> str:
        if comment.user_id is not None:
            return comment.user.profile.get_display_name
        return comment.user_name

    def get_profile_url(self, comment: MyXtdComment) -> str | None:
        return comment.user.profile.get_profile_url if comment.user_id is not None else None


class CommentReactionsSerializer(serializers.Serializer):
    likes = serializers.SerializerMethodField()
    dislikes = serializers.SerializerMethodField()

    def get_likes(self, comment: MyXtdComment) -> int:
        if hasattr(comment, "like_count_value"):
            return comment.like_count_value
        return comment.like_count()

    def get_dislikes(self, comment: MyXtdComment) -> int:
        if hasattr(comment, "dislike_count_value"):
            return comment.dislike_count_value
        return comment.dislike_count()


class CommentSerializer(serializers.ModelSerializer):
    created_at = serializers.DateTimeField(source="submit_date", read_only=True)
    text = serializers.CharField(source="comment", read_only=True, help_text="Markdown.")
    author = CommentAuthorSerializer(source="*", read_only=True)
    reactions = CommentReactionsSerializer(source="*", read_only=True)

    class Meta:
        model = MyXtdComment
        fields = ["id", "created_at", "text", "author", "reactions"]


class CommentThreadSerializer(CommentSerializer):
    """A top-level comment and its replies, oldest first."""

    replies = CommentSerializer(many=True, read_only=True)

    class Meta(CommentSerializer.Meta):
        fields = [*CommentSerializer.Meta.fields, "replies"]
