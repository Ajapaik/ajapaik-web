from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.album_service import get_album_page
from ajapaik.ajapaik.api_v2.albums.serializers import AlbumListQuerySerializer, AlbumPageSerializer
from ajapaik.ajapaik.api_v2.base import V2APIMixin


class AlbumListView(V2APIMixin, APIView):
    """Albums listed on the front page, newest first."""

    permission_classes = [AllowAny]

    @extend_schema(operation_id="albums_list", parameters=[AlbumListQuerySerializer], responses=AlbumPageSerializer)
    def get(self, request: Request) -> Response:
        serializer = AlbumListQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        return Response(AlbumPageSerializer(get_album_page(serializer.to_query())).data)
