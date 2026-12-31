from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotAuthenticated
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.photo_map.serializers import MapPhotoQuerySerializer, MapPhotosSerializer
from ajapaik.ajapaik.decorators import _is_registered_user
from ajapaik.ajapaik.gallery_service import get_map_photos
from ajapaik.ajapaik.photo_selection_service import get_selected_photo_ids


class MapPhotoListView(V2APIMixin, APIView):
    """Geotagged original photos inside the visible map area, for map markers and the side panel."""

    permission_classes = [AllowAny]

    @extend_schema(operation_id="map_photos_list", parameters=[MapPhotoQuerySerializer], responses=MapPhotosSerializer)
    def get(self, request: Request) -> Response:
        profile = request.user.profile if _is_registered_user(request.user) else None
        serializer = MapPhotoQuerySerializer(data=request.query_params, context={"profile": profile})
        serializer.is_valid(raise_exception=True)
        query = serializer.to_query()
        if query.filters.liked_only and profile is None:
            raise NotAuthenticated
        context = {"selected_photo_ids": get_selected_photo_ids(request.session) if profile else set()}
        return Response(MapPhotosSerializer(get_map_photos(profile, query), context=context).data)
