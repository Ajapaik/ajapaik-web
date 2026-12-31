from collections.abc import Collection
from dataclasses import dataclass

from django.contrib.sessions.backends.base import SessionBase
from django.db.models import QuerySet
from django.utils import timezone
from django.utils.translation import gettext as _

from ajapaik.ajapaik.models import (
    Album,
    Area,
    DifficultyFeedback,
    GeoTag,
    Photo,
    PhotoFlipSuggestion,
    Points,
    Profile,
    Skip,
    _calc_trustworthiness,
)
from ajapaik.utils import angle_diff, distance_in_meters, suggest_photo_edit

# Points for an azimuth that differs 0..15 degrees from the photo's estimated azimuth.
AZIMUTH_POINTS_BY_DEGREE_ERROR = [100, 99, 97, 93, 87, 83, 79, 73, 67, 61, 55, 46, 37, 28, 19, 10]
FLIP_SUGGESTION_POINTS = 40
# Users below this trustworthiness only get the easiest photos they have not seen.
NOVICE_TRUSTWORTHINESS = 0.25
# Session key of photo ids skipped in the current session, shared with the legacy game.
SESSION_SKIPS_KEY = "user_skip_array"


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


def _can_confirm_location(profile: Profile, photo: Photo) -> bool:
    last_confirmation = (
        photo.geotags.filter(user_id=profile.id, type=GeoTag.CONFIRMATION).order_by("-created").first()
    )
    return not last_confirmation or bool(
        photo.lat
        and photo.lon
        and (last_confirmation.lat != photo.lat and last_confirmation.lon != photo.lon)
    )


def confirm_geotag(profile: Profile, photo: Photo) -> GeotagConfirmationResult:
    """Confirm the photo's current estimated location and award points.

    A user can confirm again only after the estimated location has changed.
    """
    can_confirm = _can_confirm_location(profile, photo)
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
    return GeotagConfirmationResult(confirmed=can_confirm, geotagger_count=get_geotagger_count(photo))


@dataclass(frozen=True)
class NextPhotoToGeotag:
    # None only when there are no photos to geotag at all.
    photo: Photo | None
    # The user has geotagged or skipped every photo; the photo is one they have seen.
    user_seen_all: bool
    # Nothing new is left, not even skipped photos or ones without a correct geotag from the user.
    nothing_more_to_show: bool


def get_photos_to_geotag(album: Album | None = None, area: Area | None = None) -> QuerySet[Photo]:
    """Original photos of the album and its non-import subalbums, or of the area, or all of them."""
    photos = Photo.objects.filter(rephoto_of__isnull=True)
    if album is not None:
        photo_ids = list(album.photos.values_list("id", flat=True))
        for subalbum in album.subalbums.exclude(atype=Album.AUTO):
            photo_ids += list(subalbum.photos.values_list("id", flat=True))
        return photos.filter(pk__in=photo_ids)
    if area is not None:
        return photos.filter(area=area)
    return photos


def get_session_skipped_photo_ids(session: SessionBase) -> list:
    return session.get(SESSION_SKIPS_KEY) or []


def choose_next_photo_to_geotag(
    profile: Profile, photos: QuerySet[Photo], session_skipped_photo_ids: Collection
) -> NextPhotoToGeotag:
    """The next photo of the geotagging game, counted as viewed.

    Novices get the easiest photos they have not seen. Experienced users get unseen photos at random, then
    photos skipped in earlier sessions, then photos they have no correct geotag for, then any photo.
    """
    photo_ids = frozenset(photos.values_list("id", flat=True))
    user_geotags = GeoTag.objects.filter(user=profile, photo_id__in=photo_ids)
    geotagged_ids = set(user_geotags.distinct("photo_id").values_list("photo_id", flat=True))
    skipped_ids = set(
        Skip.objects.filter(user=profile, photo_id__in=photo_ids).distinct("photo_id").values_list("photo_id", flat=True)
    )
    seen_ids = geotagged_ids | skipped_ids
    user_seen_all = False
    nothing_more_to_show = False

    if _calc_trustworthiness(profile.pk) < NOVICE_TRUSTWORTHINESS:
        candidates = photos.exclude(id__in=seen_ids).order_by("suggestion_level", "-confidence")
        if not candidates.exists():
            user_seen_all = True
            candidates = photos.order_by("?")
    else:
        candidates = photos.exclude(id__in=seen_ids).order_by("?")
        if not candidates.exists():
            user_seen_all = True
            candidates = (
                photos.filter(id__in=skipped_ids - geotagged_ids)
                .exclude(id__in=session_skipped_photo_ids)
                .order_by("?")
            )
            if not candidates.exists():
                incorrect_ids = set(
                    user_geotags.filter(is_correct=False).distinct("photo_id").values_list("photo_id", flat=True)
                )
                correct_ids = set(
                    user_geotags.filter(is_correct=True).distinct("photo_id").values_list("photo_id", flat=True)
                )
                candidates = photos.filter(id__in=incorrect_ids - correct_ids).order_by("?")
                if not candidates.exists():
                    candidates = photos.order_by("?")
                    nothing_more_to_show = True

    photo = candidates.first()
    if photo is not None:
        photo.view_count += 1
        photo.light_save()
    return NextPhotoToGeotag(photo=photo, user_seen_all=user_seen_all, nothing_more_to_show=nothing_more_to_show)


def skip_photo_to_geotag(profile: Profile, photo: Photo, session: SessionBase) -> None:
    """Remember that the user skipped the photo; skipped photos come back only in later sessions."""
    Skip.objects.create(user=profile, photo=photo)
    session[SESSION_SKIPS_KEY] = [*get_session_skipped_photo_ids(session), photo.id]
    session.modified = True


def add_difficulty_feedback(profile: Profile, photo: Photo, geotag: GeoTag, level: int) -> DifficultyFeedback:
    """Rate how hard the photo was to geotag; the photo's difficulty is an average weighed by trustworthiness."""
    feedback = DifficultyFeedback.objects.create(
        user_profile=profile,
        level=level,
        photo=photo,
        trustworthiness=_calc_trustworthiness(profile.pk),
        geotag=geotag,
    )
    photo.set_calculated_fields()
    photo.save()
    return feedback


@dataclass(frozen=True)
class GeotaggingState:
    """What the geotagging game shows about a photo besides its details."""

    geotagger_count: int
    geotagger_with_azimuth_count: int
    # The photo has a location that the user has not confirmed yet.
    viewer_can_confirm_location: bool


def get_geotagging_state(profile: Profile, photo: Photo) -> GeotaggingState:
    geotags = GeoTag.objects.filter(photo=photo)
    return GeotaggingState(
        geotagger_count=get_geotagger_count(photo),
        geotagger_with_azimuth_count=geotags.filter(azimuth__isnull=False).distinct("user").count(),
        viewer_can_confirm_location=photo.lat is not None
        and photo.lon is not None
        and _can_confirm_location(profile, photo),
    )

