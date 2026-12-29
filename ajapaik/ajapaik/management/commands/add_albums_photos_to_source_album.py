from typing import Any

from django.core.management.base import BaseCommand, CommandParser

from ajapaik.ajapaik.models import AlbumPhoto


class Command(BaseCommand):
    help = "Adds all photos of albums to the corresponding source albums"

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument(
            "album_ids",
            nargs="+",
            type=int,
            help="Imported album ids, where there are photos which are not in source album",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        album_ids: list[int] = options["album_ids"]

        if album_ids:
            album_photos = AlbumPhoto.objects.filter(album_id__in=album_ids)
            for album_photo in album_photos:
                album_photo.photo.add_to_source_album()
