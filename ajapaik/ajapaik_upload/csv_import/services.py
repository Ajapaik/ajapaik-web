import csv
import os
import shutil
import stat
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4
from zipfile import ZipFile

from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import UploadedFile
from django.utils.translation import gettext as _

from ajapaik.ajapaik.models import (
    Album,
    AlbumPhoto,
    GeoTag,
    Licence,
    Photo,
    Points,
    Profile,
    Source,
)
from ajapaik.ajapaik.utils import ImportBlacklistService

REQUIRED_COLUMNS = ("file", "album", "person_album")


class CsvImportFormatError(ValueError):
    """The CSV file is missing required columns."""

    def __init__(self, missing_columns: list[str]) -> None:
        super().__init__(f"Missing CSV columns: {', '.join(missing_columns)}")
        self.missing_columns = missing_columns


@dataclass
class CsvImportResult:
    # Each error: {"code": str, "message": str, "list": list}
    errors: list[dict[str, Any]] = field(default_factory=list)
    imported_photo_ids: list[int] = field(default_factory=list)

    @property
    def success(self) -> bool:
        return not self.errors

    @property
    def rejected(self) -> bool:
        """True when the whole upload was refused and nothing was imported."""
        return any(error["code"] == "unsafe_archive_paths" for error in self.errors)

    def add_error(self, code: str, message: str, items: list[Any]) -> None:
        if items:
            self.errors.append({"code": code, "message": message, "list": list(set(items))})


def validate_csv_columns(csv_lines: list[str]) -> None:
    fieldnames = csv.DictReader(csv_lines, delimiter=",", quotechar='"').fieldnames or []
    missing = [column for column in REQUIRED_COLUMNS if column not in fieldnames]
    if missing:
        raise CsvImportFormatError(missing)


def _unsafe_archive_members(zip_ref: ZipFile, target_folder: str) -> list[str]:
    root = os.path.realpath(target_folder)
    unsafe = []
    for name in zip_ref.namelist():
        target = os.path.realpath(os.path.join(root, name))
        if os.path.commonpath([root, target]) != root:
            unsafe.append(name)
    return unsafe


def _remove_read_only(action: Any, name: str, exc: Any) -> None:
    os.chmod(name, stat.S_IWRITE)
    os.remove(name)


def _extract_archive(
    zip_file: UploadedFile, upload_folder: str, result: CsvImportResult
) -> list[str]:
    """Move top-level archive files into ``upload_folder``.

    Returns paths that already existed and were not replaced. When the archive
    contains paths escaping the import folder, nothing is extracted and an
    ``unsafe_archive_paths`` error is recorded.
    """
    existing_file_list: list[str] = []
    import_folder = f"{settings.MEDIA_ROOT}/import"
    zip_filename = f"{settings.MEDIA_ROOT}/import{uuid4()!s}.zip"

    with default_storage.open(zip_filename, "wb+") as destination:
        for chunk in zip_file.chunks():
            destination.write(chunk)

    with ZipFile(zip_filename, "r") as zip_ref:
        unsafe_members = _unsafe_archive_members(zip_ref, import_folder)
        if not unsafe_members:
            zip_ref.extractall(import_folder)

    if unsafe_members:
        os.remove(zip_filename)
        result.add_error(
            "unsafe_archive_paths",
            _("The archive contains unsafe file paths, nothing was imported:"),
            unsafe_members,
        )
        return existing_file_list

    for name in os.listdir(import_folder):
        if "." in name:
            os.chmod(f"{import_folder}/{name}", 0o0664)
            if not os.path.exists(f"{upload_folder}/{name}"):
                shutil.move(os.path.join(import_folder, name), upload_folder)
            else:
                existing_file_list.append(upload_folder + name)
                os.remove(f"{import_folder}/{name}")
        else:
            shutil.rmtree(f"{import_folder}/{name}", onerror=_remove_read_only)
    os.remove(zip_filename)
    os.rmdir(import_folder)

    return existing_file_list


def _optional(row: dict[str, str], column: str) -> str | None:
    return row[column] if column in row else None


def import_photos_from_csv(
    csv_lines: list[str], zip_file: UploadedFile | None, profile: Profile
) -> CsvImportResult:
    """Import photos described by CSV rows, optionally extracting images from a ZIP.

    Raises ``CsvImportFormatError`` before touching files when required columns are missing.
    Row-level problems are reported in ``CsvImportResult.errors``; valid rows are still imported.
    """
    validate_csv_columns(csv_lines)

    result = CsvImportResult()
    existing_file_list: list[str] = []
    file_list: list[str] = []
    missing_album_list: list[Any] = []
    missing_licence_list: list[str] = []
    not_found_list: list[str] = []
    skipped_list: list[str] = []
    blacklisted_list: list[str] = []
    unique_album_list: list[int] = []
    upload_folder = f"{settings.MEDIA_ROOT}/uploads/"
    final_image_folder = "uploads/"

    if zip_file is not None:
        existing_file_list = _extract_archive(zip_file, upload_folder, result)
        if not result.success:
            return result

    for row in csv.DictReader(csv_lines, delimiter=",", quotechar='"'):
        file_list.append(final_image_folder + row["file"])

    existing_photos = Photo.objects.filter(image__in=file_list).values_list(
        "image", flat=True
    )

    import_blacklist_service = ImportBlacklistService()

    for row in csv.DictReader(csv_lines, delimiter=",", quotechar='"'):
        if existing_photos.exists() and f"{upload_folder}{row['file']}" in list(
            existing_photos
        ):
            skipped_list.append(row["file"])
            continue
        album_ids = row["album"].replace(" ", "").split(",")
        person_album_ids = row["person_album"].replace(" ", "").split(",")
        geography = None
        lat = None
        lon = None
        licence = None
        source = None
        source_key = None
        if "lat" in row.keys() and row["lat"] != "":
            lat = row["lat"]
        if "lon" in row.keys() and row["lon"] != "":
            lon = row["lon"]
        if lat and lon:
            geography = Point(x=float(lon), y=float(lat), srid=4326)
        if "licence" in row:
            licence = Licence.objects.filter(id=row["licence"]).first()
            if licence is None and not row["licence"] in missing_licence_list:
                missing_licence_list.append(row["licence"])
        if "source" in row:
            source = Source.objects.filter(id=row["source"]).first()
        if "source_key" in row:
            source_key = row["source_key"]

            if source_key and import_blacklist_service.is_blacklisted(source_key):
                blacklisted_list.append(row["file"])
                continue

        try:
            photo = Photo(
                image=upload_folder + row["file"],
                author=_optional(row, "author"),
                keywords=_optional(row, "keywords"),
                lat=lat,
                lon=lon,
                geography=geography,
                source=source,
                source_key=source_key,
                source_url=_optional(row, "source_url"),
                date_text=_optional(row, "date_text"),
                licence=licence,
                user=profile,
                description=_optional(row, "description"),
                title=_optional(row, "title"),
                types=_optional(row, "types"),
            )
            photo.save()
            photo = Photo.objects.get(id=photo.id)
            photo.image.name = final_image_folder + row["file"]
            for translated_field in (
                "description_et",
                "description_en",
                "description_fi",
                "description_ru",
                "title_et",
                "title_en",
                "title_fi",
                "title_ru",
            ):
                value = _optional(row, translated_field)
                if value:
                    setattr(photo, translated_field, value)
            photo.light_save()

            if geography:
                geotag = GeoTag(
                    lat=lat,
                    lon=lon,
                    origin=GeoTag.SOURCE,
                    type=GeoTag.SOURCE_GEOTAG,
                    map_type=GeoTag.NO_MAP,
                    photo=photo,
                    is_correct=True,
                    trustworthiness=0.07,
                    geography=geography,
                )
                geotag.save()
        except FileNotFoundError as not_found:
            not_found_list.append(not_found.filename.replace(upload_folder, ""))
            continue

        result.imported_photo_ids.append(photo.id)

        for album_id in album_ids:
            try:
                album_id = int(album_id)
            except Exception as e:
                print(e)
                continue
            album = Album.objects.filter(id=album_id).first()
            if album is None:
                missing_album_list.append(album_id)
            else:
                if album_id not in unique_album_list:
                    unique_album_list.append(album_id)
                ap = AlbumPhoto(photo=photo, album=album, type=AlbumPhoto.CURATED)
                ap.save()

                points_for_curating = Points(
                    action=Points.PHOTO_CURATION,
                    photo=photo,
                    points=50,
                    user=profile,
                    created=photo.created,
                    album=album,
                )
                points_for_curating.save()

                if not album.cover_photo:
                    album.cover_photo = photo
                    album.light_save()

        for person_album_id in person_album_ids:
            try:
                person_album_id = int(person_album_id)
            except Exception as e:
                print(e)
                continue
            album = Album.objects.filter(id=person_album_id).first()
            if album is None:
                missing_album_list.append(person_album_id)
            else:
                if person_album_id not in unique_album_list:
                    unique_album_list.append(person_album_id)
                ap = AlbumPhoto(photo=photo, album=album, type=AlbumPhoto.FACE_TAGGED)
                ap.save()

                if not album.cover_photo:
                    album.cover_photo = photo
                    album.light_save()

    all_albums = Album.objects.filter(id__in=unique_album_list)
    if all_albums.exists():
        for album in all_albums:
            album.set_calculated_fields()
            album.light_save()
        Album.sync_parent_calculated_fields_for(all_albums)

    result.add_error(
        "existing_files",
        "The following images already existed on the server, they were not replaced:",
        existing_file_list,
    )
    result.add_error(
        "missing_licences", "The following licences do not exist:", missing_licence_list
    )
    result.add_error(
        "missing_albums",
        "The albums with following IDs do not exist:",
        missing_album_list,
    )
    result.add_error(
        "missing_files",
        "Some files are missing from disk, thus they were not added:",
        not_found_list,
    )
    result.add_error(
        "already_imported",
        "Some imports were skipped since they already exist on Ajapaik:",
        skipped_list,
    )
    result.add_error(
        "blacklisted",
        "Some images are blacklisted from Ajapaik, they were not added",
        blacklisted_list,
    )
    return result
