import zipfile

from django.core.files.uploadedfile import UploadedFile
from django.utils.translation import gettext as _
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers, status
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from ajapaik.ajapaik.api_v2.base import V2APIMixin
from ajapaik.ajapaik.api_v2.permissions import IsCsvUploader
from ajapaik.ajapaik_upload.csv_import.services import (
    CsvImportFormatError,
    import_photos_from_csv,
    validate_csv_columns,
)


class CsvImportRequestSerializer(serializers.Serializer):
    csv_file = serializers.FileField()
    zip_file = serializers.FileField(required=False)

    def validate_csv_file(self, value: UploadedFile) -> list[str]:
        try:
            lines = value.read().decode("utf-8").splitlines()
        except UnicodeDecodeError as exc:
            raise serializers.ValidationError(
                _("The CSV file must be UTF-8 encoded.")
            ) from exc
        try:
            validate_csv_columns(lines)
        except CsvImportFormatError as exc:
            raise serializers.ValidationError(
                _("The CSV file is missing required columns: %(columns)s")
                % {"columns": ", ".join(exc.missing_columns)}
            ) from exc
        return lines

    def validate_zip_file(self, value: UploadedFile) -> UploadedFile:
        if not zipfile.is_zipfile(value):
            raise serializers.ValidationError(_("The archive must be a ZIP file."))
        return value


class CsvImportErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    items = serializers.ListField(source="list")


class CsvImportResultSerializer(serializers.Serializer):
    success = serializers.BooleanField()
    imported_photo_ids = serializers.ListField(child=serializers.IntegerField())
    errors = CsvImportErrorSerializer(many=True)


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
