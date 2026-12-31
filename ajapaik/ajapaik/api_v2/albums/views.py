from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.album_service import add_photos_to_albums, get_album_detail, get_album_page
from ajapaik.ajapaik.api_v2.albums.serializers import (
    AlbumDetailSerializer,
    AlbumListQuerySerializer,
    AlbumPageSerializer,
    AlbumPhotoAdditionRequestSerializer,
    AlbumPhotoAdditionsSerializer,
)
from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.decorators import _is_registered_user


class AlbumListView(V2APIMixin, APIView):
    """Albums listed on the front page, newest first."""

    permission_classes = [AllowAny]

    @extend_schema(operation_id="albums_list", parameters=[AlbumListQuerySerializer], responses=AlbumPageSerializer)
    def get(self, request: Request) -> Response:
        serializer = AlbumListQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return Response(AlbumPageSerializer(get_album_page(serializer.to_query())).data)



class AlbumDetailView(V2APIMixin, APIView):
    """A curated, collection or person album with its statistics. Its photos are listed by ``/photos/?album=``.

    Private albums are only shown to their owner, staff and superusers; others get 404.
    """

    permission_classes = [AllowAny]

    @extend_schema(responses=AlbumDetailSerializer)
    def get(self, request: Request, album_id: int) -> Response:
        profile = request.user.profile if _is_registered_user(request.user) else None
        detail = get_album_detail(album_id, profile)
        if detail is None:
            raise NotFound
        return Response(AlbumDetailSerializer(detail).data)


class AlbumPhotoAdditionView(V2APIMixin, APIView):
    """Add photos to albums, for example the photo selection; earns re-curation points for each new link."""

    @extend_schema(
        request=AlbumPhotoAdditionRequestSerializer,
        responses={status.HTTP_201_CREATED: AlbumPhotoAdditionsSerializer},
    )
    def post(self, request: Request) -> Response:
        profile = request.user.profile
        serializer = AlbumPhotoAdditionRequestSerializer(data=request.data, context={"profile": profile})
        serializer.is_valid(raise_exception=True)
        additions = add_photos_to_albums(
            profile, serializer.validated_data["album_ids"], serializer.validated_data["photo_ids"]
        )
        return Response(AlbumPhotoAdditionsSerializer(additions).data, status=status.HTTP_201_CREATED)

