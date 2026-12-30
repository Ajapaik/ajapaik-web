from dataclasses import dataclass

from django.db.models import QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _

from ajapaik.ajapaik.models import (
    GeoTag,
    Photo,
    PhotoFlipSuggestion,
    Points,
    Profile,
    _calc_trustworthiness,
)
from ajapaik.utils import angle_diff, distance_in_meters, suggest_photo_edit

# Points for an azimuth that differs 0..15 degrees from the photo's estimated azimuth.
AZIMUTH_POINTS_BY_DEGREE_ERROR = [100, 99, 97, 93, 87, 83, 79, 73, 67, 61, 55, 46, 37, 28, 19, 10]
FLIP_SUGGESTION_POINTS = 40


@dataclass(frozen=True)
class GeotagResult:
    geotag: GeoTag
    # Points for the geotag, including points for a flip suggestion.
    points: int
    estimated_lat: float | None
    estimated_lon: float | None
    estimated_azimuth: float | None
    geotagger_count: int
    heatmap_points: list[list[float]]
    feedback_message: str
    # None when no flip was suggested; False when the suggestion was not accepted.
    was_flip_successful: bool | None
    flip_response: str


@dataclass(frozen=True)
class GeotagConfirmationResult:
    # False when the user has already confirmed the photo's current location.
    confirmed: bool
    geotagger_count: int


def get_geotagger_count(photo: Photo) -> int:
    return GeoTag.objects.filter(photo=photo).distinct("user").count()


def get_photo_geotags(photo: Photo) -> QuerySet[GeoTag]:
    """All geotags of a photo, newest first."""
    return GeoTag.objects.filter(photo=photo).select_related("user").order_by("-created", "-id")


def _location_score(geotag: GeoTag, photo: Photo, trust: float) -> float:
    if geotag.origin != GeoTag.GAME:
        return int(trust * 100)
    if len(photo.geotags.all()) == 1:
        return max(20, int(300 * trust))
    # TODO: How bulletproof is this? 0 score geotags happen then and again
    try:
        error_in_meters = distance_in_meters(photo.lon, photo.lat, geotag.lon, geotag.lat)
        return int(130 * max(0, min(1, (1 - (error_in_meters - 15) / float(94 - 15)))))
    except TypeError:
        return 0


def _azimuth_score(geotag: GeoTag, photo: Photo) -> int:
    if not (geotag.azimuth_correct and photo.azimuth and geotag.azimuth):
        return 0
    difference = int(angle_diff(photo.azimuth, geotag.azimuth))
    if difference <= 15:
        return AZIMUTH_POINTS_BY_DEGREE_ERROR[difference]
    return 0


def add_geotag(profile: Profile, new_geotag: GeoTag) -> GeotagResult:
    """Save an unsaved geotag of ``new_geotag.photo`` by ``profile``, re-estimate the photo's location and award points.

    If ``new_geotag.photo_flipped`` is set, the geotag also suggests flipping the photo.
    """
    flip_points = 0
    flip_response = ""
    was_flip_successful = None
    new_geotag.user = profile
    trust = _calc_trustworthiness(profile.id)
    new_geotag.trustworthiness = trust
    tagged_photo = new_geotag.photo
    # user flips, photo is flipped -> flip back
    # user flips, photo isn't flipped -> flip
    # user doesn't flip, photo is flipped -> leave flipped
    # user doesn't flip, photo isn't flipped -> leave as is
    if new_geotag.photo_flipped:
        original_photo = Photo.objects.filter(id=tagged_photo.id).first()
        flip_response, flip_suggestions, was_flip_successful, flip_points = suggest_photo_edit(
            [],
            "flip",
            not original_photo.flip,
            Points,
            FLIP_SUGGESTION_POINTS,
            Points.FLIP_PHOTO,
            PhotoFlipSuggestion,
            tagged_photo,
            profile,
            flip_response,
            "do_flip",
        )
        PhotoFlipSuggestion.objects.bulk_create(flip_suggestions)
    new_geotag.save()
    initial_lat = tagged_photo.lat
    initial_lon = tagged_photo.lon
    # Calculate new lat, lon, confidence, suggestion_level, azimuth, azimuth_confidence, geotag_count for photo
    tagged_photo.set_calculated_fields()
    tagged_photo.latest_geotag = timezone.now()
    tagged_photo.save()
    processed_tagged_photo = Photo.objects.filter(pk=tagged_photo.id).get()
    processed_geotag = GeoTag.objects.filter(pk=new_geotag.id).get()

    score = _location_score(processed_geotag, tagged_photo, trust)
    if processed_geotag.hint_used:
        score *= 0.75
    azimuth_score = _azimuth_score(processed_geotag, tagged_photo)
    processed_geotag.azimuth_score = azimuth_score
    processed_geotag.score = score + azimuth_score
    processed_geotag.save()
    Points(
        user=profile,
        action=Points.GEOTAG,
        geotag=processed_geotag,
        points=processed_geotag.score,
        created=timezone.now(),
        photo=processed_geotag.photo,
    ).save()
    geotags_for_this_photo = GeoTag.objects.filter(photo=tagged_photo)
    geotagger_count = geotags_for_this_photo.distinct("user").count()
    heatmap_points = [[x.lat, x.lon] for x in geotags_for_this_photo]
    profile.set_calculated_fields()

    feedback_message = ""
    processed_photo = Photo.objects.filter(pk=tagged_photo.pk).first()
    if processed_geotag.origin == GeoTag.GAME and processed_photo:
        if processed_photo.lat == initial_lat and processed_photo.lon == initial_lon:
            feedback_message = _(
                "Your contribution didn't change the estimated location for the photo, not yet anyway."
            )
        else:
            feedback_message = _("The photo has been mapped to a new location thanks to you.")
        if geotags_for_this_photo.count() == 1:
            feedback_message = _("Your suggestion was first.")
    for album in processed_photo.albums.all():
        qs = album.get_geotagged_historic_photo_queryset_with_subalbums()
        album.geotagged_photo_count_with_subalbums = qs.count()
        album.light_save()

    return GeotagResult(
        geotag=processed_geotag,
        points=processed_geotag.score + flip_points,
        estimated_lat=processed_tagged_photo.lat,
        estimated_lon=processed_tagged_photo.lon,
        estimated_azimuth=processed_tagged_photo.azimuth,
        geotagger_count=geotagger_count,
        heatmap_points=heatmap_points,
        feedback_message=feedback_message,
        was_flip_successful=was_flip_successful,
        flip_response=flip_response,
    )


def confirm_geotag(profile: Profile, photo: Photo) -> GeotagConfirmationResult:
    """Confirm the photo's current estimated location and award points.

    A user can confirm again only after the estimated location has changed.
    """
    last_confirmation = (
        photo.geotags.filter(user_id=profile.id, type=GeoTag.CONFIRMATION).order_by("-created").first()
    )
    can_confirm = not last_confirmation or (
        photo.lat
        and photo.lon
        and (last_confirmation.lat != photo.lat and last_confirmation.lon != photo.lon)
    )
    if can_confirm:
        trust = _calc_trustworthiness(profile.id)
        confirmed_geotag = GeoTag(
            lat=photo.lat,
            lon=photo.lon,
            origin=GeoTag.MAP_VIEW,
            type=GeoTag.CONFIRMATION,
            map_type=GeoTag.OPEN_STREETMAP,
            hint_used=True,
            user=profile,
            photo=photo,
            is_correct=True,
            score=max(1, int(trust * 50)),
            azimuth_score=0,
            trustworthiness=trust,
        )
        if photo.azimuth:
            confirmed_geotag.azimuth = photo.azimuth
            confirmed_geotag.azimuth_correct = True
        confirmed_geotag.save()
        Points(
            user=profile,
            action=Points.GEOTAG,
            geotag=confirmed_geotag,
            points=confirmed_geotag.score,
            created=timezone.now(),
            photo=photo,
        ).save()
        photo.latest_geotag = timezone.now()
        photo.save()
        profile.set_calculated_fields()
    return GeotagConfirmationResult(confirmed=bool(can_confirm), geotagger_count=get_geotagger_count(photo))
