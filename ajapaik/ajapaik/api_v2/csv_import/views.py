from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.csv_import.serializers import (
    CsvImportRequestSerializer,
    CsvImportResultSerializer,
)
from ajapaik.ajapaik.api_v2.permissions import IsCsvUploader
from ajapaik.ajapaik_upload.csv_import.services import import_photos_from_csv


class CsvImportView(V2APIMixin, APIView):
    """Import photos from a CSV file, optionally with a ZIP of image files."""

    permission_classes = [IsCsvUploader]
    parser_classes = [MultiPartParser]

    @extend_schema(
        request=CsvImportRequestSerializer,
        responses={
            200: CsvImportResultSerializer,
            400: OpenApiResponse(
                description="Invalid upload, or the archive was rejected and nothing was imported."
            ),
        },
    )
    def post(self, request: Request) -> Response:
        serializer = CsvImportRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = import_photos_from_csv(
            serializer.validated_data["csv_file"],
            serializer.validated_data.get("zip_file"),
            request.user.profile,
        )
        return Response(
            CsvImportResultSerializer(result).data,
            status=status.HTTP_400_BAD_REQUEST if result.rejected else status.HTTP_200_OK,
        )
