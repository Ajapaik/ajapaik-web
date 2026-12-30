import zipfile

from django.core.files.uploadedfile import UploadedFile
from django.utils.translation import gettext as _
from rest_framework import serializers

from ajapaik.ajapaik_upload.csv_import.services import CsvImportFormatError, validate_csv_columns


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
