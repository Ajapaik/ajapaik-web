from argparse import ArgumentParser
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from ajapaik.ajapaik.models import Album


class Command(BaseCommand):
    help = "Will run set_calculated_fields and save for one or every album"

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument(
            "album_id",
            nargs="?",
            type=int,
            default=None,
            help="Optional album ID to recalculate",
        )

    def handle(self, *args: Any, **options: Any) -> None:
        album_id = options.get("album_id")
        if album_id is not None:
            try:
                album = Album.objects.get(pk=album_id)
            except Album.DoesNotExist as exc:
                raise CommandError(f"Album {album_id} does not exist") from exc
            album.set_calculated_fields()
            album.save()
            self.stdout.write(
                f"Updated album {album_id}: {album.photo_count_with_subalbums} photos"
            )
        else:
            for album in Album.objects.all().iterator():
                album.set_calculated_fields()
                album.save()
