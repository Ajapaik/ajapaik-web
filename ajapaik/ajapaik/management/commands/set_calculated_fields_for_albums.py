from django.core.management.base import BaseCommand

from ajapaik.ajapaik.models import Album


class Command(BaseCommand):
    help = "Will run set_calculated_fields and save for one or every album"

    def add_arguments(self, parser):
        parser.add_argument(
            "album_id",
            nargs="?",
            type=int,
            default=None,
            help="Optional album ID to recalculate",
        )

    def handle(self, *args, **options):
        album_id = options.get("album_id")
        if album_id:
            album = Album.objects.get(pk=album_id)
            album.set_calculated_fields()
            album.save()
            print(f"Updated album {album_id}: {album.photo_count_with_subalbums} photos")
        else:
            for album in Album.objects.all():
                album.set_calculated_fields()
                album.save()
