from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.statistics.serializers import GeneralStatisticsSerializer
from ajapaik.ajapaik.statistics_service import get_general_statistics


class GeneralStatisticsView(V2APIMixin, APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses=GeneralStatisticsSerializer)
    def get(self, request: Request) -> Response:
        return Response(GeneralStatisticsSerializer(get_general_statistics()).data)
