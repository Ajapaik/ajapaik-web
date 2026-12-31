from collections.abc import Sequence

from ajapaik.ajapaik.models import Album, AlbumPhoto, Licence, Photo, Profile

# CC BY 4.0, given to photos uploaded by their author.
AUTHOR_LICENCE_ID = 17


def add_user_photo(profile: Profile, photo: Photo, albums: Sequence[Album]) -> Photo:
    """Save an unsaved historic photo uploaded by ``profile`` and add it to ``albums``.

    A photo uploaded by its author is credited to the uploader under CC BY 4.0.
    """
    photo.user = profile
    if photo.uploader_is_author:
        photo.author = profile.get_display_name
        photo.licence = Licence.objects.get(id=AUTHOR_LICENCE_ID)
    photo.save()
    photo.set_aspect_ratio()
    photo.find_similar()

    AlbumPhoto.objects.bulk_create(
        [AlbumPhoto(photo=photo, album=album, type=AlbumPhoto.UPLOADED, profile=profile) for album in albums]
    )
    for album in albums:
        album.set_calculated_fields()
        album.light_save()
    Album.sync_parent_calculated_fields_for(albums)
    photo.add_to_source_album()
    return photo
