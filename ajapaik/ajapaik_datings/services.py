import datetime
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.db.models import BooleanField, Exists, OuterRef, QuerySet, Value

from ajapaik.ajapaik.models import Dating, DatingConfirmation, Photo, Points, Profile

# Used when a dating is open-ended on one side; same as the Dating model defaults.
DEFAULT_START = datetime.date(1000, 1, 1)
DEFAULT_END = datetime.date(3000, 1, 1)


class DatingAlreadyExists(Exception):
    """The profile has already added the same dating to this photo."""


class DatingAlreadyConfirmed(Exception):
    """The profile has already confirmed this dating."""


class OwnDatingConfirmation(Exception):
    """A profile tried to confirm its own dating."""


@dataclass(frozen=True)
class NewDating:
    raw: str | None = None
    comment: str | None = None
    start: datetime.date | None = None
    start_approximate: bool = False
    start_accuracy: int | None = None
    end: datetime.date | None = None
    end_approximate: bool = False
    end_accuracy: int | None = None


def get_photo_datings(photo: Photo, profile: Profile | None) -> QuerySet[Dating]:
    """Datings of a photo, oldest first, with confirmations prefetched.

    Each dating is annotated with ``this_user_has_confirmed`` for ``profile``.
    """
    if profile is None:
        confirmed_by_profile = Value(False, output_field=BooleanField())
    else:
        confirmed_by_profile = Exists(
            DatingConfirmation.objects.filter(confirmation_of=OuterRef("pk"), profile=profile)
        )
    return (
        photo.datings.select_related("profile")
        .prefetch_related("confirmations")
        .annotate(this_user_has_confirmed=confirmed_by_profile)
        .order_by("created")
    )


def _update_photo_dating_stats(photo: Photo, latest: datetime.datetime, update_first: bool) -> None:
    photo.latest_dating = latest
    update_fields = ["latest_dating", "dating_count"]
    if update_first:
        if not photo.first_dating:
            photo.first_dating = latest
        update_fields.append("first_dating")
    photo.dating_count = (
        photo.datings.count()
        + DatingConfirmation.objects.filter(confirmation_of__photo=photo).count()
    )
    photo.light_save(update_fields=update_fields)


def add_dating(profile: Profile, photo: Photo, new_dating: NewDating) -> Dating:
    """Add a dating by ``profile`` and award points. Raises ``DatingAlreadyExists``."""
    if Dating.objects.filter(profile=profile, raw=new_dating.raw, photo=photo).exists():
        raise DatingAlreadyExists

    with transaction.atomic():
        dating = Dating(
            photo=photo,
            profile=profile,
            raw=new_dating.raw,
            comment=new_dating.comment,
            start=new_dating.start or DEFAULT_START,
            start_approximate=new_dating.start_approximate,
            start_accuracy=new_dating.start_accuracy,
            end=new_dating.end or DEFAULT_END,
            end_approximate=new_dating.end_approximate,
            end_accuracy=new_dating.end_accuracy,
        )
        dating.save()
        _update_photo_dating_stats(photo, dating.created, update_first=True)
        Points(
            user=profile,
            action=Points.DATING,
            photo=photo,
            dating=dating,
            points=settings.DATING_POINTS,
            created=dating.created,
        ).save()
    return dating


def confirm_dating(profile: Profile, dating: Dating) -> DatingConfirmation:
    """Confirm someone else's dating and award points.

    Raises ``OwnDatingConfirmation`` or ``DatingAlreadyConfirmed``.
    """
    if dating.profile_id is not None and dating.profile_id == profile.id:
        raise OwnDatingConfirmation
    if DatingConfirmation.objects.filter(confirmation_of=dating, profile=profile).exists():
        raise DatingAlreadyConfirmed

    with transaction.atomic():
        confirmation = DatingConfirmation(confirmation_of=dating, profile=profile)
        confirmation.save()
        photo = dating.photo
        _update_photo_dating_stats(photo, confirmation.created, update_first=False)
        Points(
            user=profile,
            action=Points.DATING_CONFIRMATION,
            dating_confirmation=confirmation,
            points=settings.DATING_CONFIRMATION_POINTS,
            photo=photo,
            created=confirmation.created,
        ).save()
    return confirmation
