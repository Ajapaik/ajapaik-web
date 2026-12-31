from dataclasses import dataclass
from enum import StrEnum

from ajapaik.ajapaik.models import (
    Photo,
    PhotoFlipSuggestion,
    PhotoInvertSuggestion,
    PhotoRotationSuggestion,
    PhotoSceneSuggestion,
    PhotoViewpointElevationSuggestion,
    Points,
    Profile,
)
from ajapaik.utils import SuggestionStatus, can_action_be_done, record_photo_suggestion

SCENE_SUGGESTION_POINTS = 20
VIEWPOINT_ELEVATION_SUGGESTION_POINTS = 20
ROTATION_SUGGESTION_POINTS = 20
FLIP_SUGGESTION_POINTS = 40
INVERT_SUGGESTION_POINTS = 20

ROTATIONS = (0, 90, 180, 270)


class SuggestionResultStatus(StrEnum):
    SAVED = SuggestionStatus.SAVED.value
    CHANGED = SuggestionStatus.CHANGED.value
    ALREADY_SUGGESTED = SuggestionStatus.ALREADY_SUGGESTED.value


def to_iiif_rotation(rotated: int | None) -> int | None:
    """Stored rotation (counter-clockwise, applied after the flip) as IIIF rotation (clockwise, after mirroring)."""
    if rotated is None:
        return None
    return (360 - rotated) % 360


def from_iiif_rotation(rotation: int) -> int:
    """IIIF rotation (clockwise, after mirroring) as stored rotation (counter-clockwise, applied after the flip)."""
    return (360 - rotation) % 360


@dataclass(frozen=True)
class SuggestionResult:
    status: SuggestionResultStatus
    consensus_follows_suggestion: bool
    points: int


@dataclass(frozen=True)
class CategoryChanges:
    scene: int | None = None
    viewpoint_elevation: int | None = None


@dataclass(frozen=True)
class PhotoCategories:
    photo: Photo
    my_scene: int | None
    my_viewpoint_elevation: int | None


@dataclass(frozen=True)
class CategorySuggestionResults:
    categories: PhotoCategories
    scene: SuggestionResult | None
    viewpoint_elevation: SuggestionResult | None


@dataclass(frozen=True)
class TransformationChanges:
    """The wanted state of the image as in IIIF Image API 3: mirrored first, then rotated ``rotation`` degrees clockwise."""

    flip: bool | None = None
    invert: bool | None = None
    rotation: int | None = None


@dataclass(frozen=True)
class PhotoTransformations:
    photo: Photo
    my_flip: bool | None
    my_invert: bool | None
    my_rotation: int | None


@dataclass(frozen=True)
class TransformationSuggestionResults:
    transformations: PhotoTransformations
    flip: SuggestionResult | None
    invert: SuggestionResult | None
    rotation: SuggestionResult | None


def _latest_value(model, photo: Photo, profile: Profile, key: str):
    suggestion = model.objects.filter(photo=photo, proposer=profile).order_by("-created").first()
    return getattr(suggestion, key) if suggestion is not None else None


def _suggest(key, value, score, action, model, photo, profile, function_name=None) -> SuggestionResult:
    outcome = record_photo_suggestion(key, value, Points, score, action, model, photo, profile, function_name)
    if outcome.new_suggestion is not None:
        outcome.new_suggestion.save()
    return SuggestionResult(
        status=SuggestionResultStatus(outcome.status.value),
        consensus_follows_suggestion=outcome.consensus_follows_suggestion,
        points=outcome.points,
    )


def get_photo_categories(photo: Photo, profile: Profile) -> PhotoCategories:
    return PhotoCategories(
        photo=photo,
        my_scene=_latest_value(PhotoSceneSuggestion, photo, profile, "scene"),
        my_viewpoint_elevation=_latest_value(
            PhotoViewpointElevationSuggestion, photo, profile, "viewpoint_elevation"
        ),
    )


def suggest_photo_categories(profile: Profile, photo: Photo, changes: CategoryChanges) -> CategorySuggestionResults:
    """Record the user's scene and viewpoint elevation suggestions; the photo follows the majority."""
    scene = None
    if changes.scene is not None:
        scene = _suggest(
            "scene", changes.scene, SCENE_SUGGESTION_POINTS, Points.CATEGORIZE_SCENE,
            PhotoSceneSuggestion, photo, profile,
        )
    viewpoint_elevation = None
    if changes.viewpoint_elevation is not None:
        viewpoint_elevation = _suggest(
            "viewpoint_elevation", changes.viewpoint_elevation, VIEWPOINT_ELEVATION_SUGGESTION_POINTS,
            Points.ADD_VIEWPOINT_ELEVATION, PhotoViewpointElevationSuggestion, photo, profile,
        )
    return CategorySuggestionResults(
        categories=get_photo_categories(photo, profile), scene=scene, viewpoint_elevation=viewpoint_elevation
    )


def get_photo_transformations(photo: Photo, profile: Profile) -> PhotoTransformations:
    return PhotoTransformations(
        photo=photo,
        my_flip=_latest_value(PhotoFlipSuggestion, photo, profile, "flip"),
        my_invert=_latest_value(PhotoInvertSuggestion, photo, profile, "invert"),
        my_rotation=_latest_value(PhotoRotationSuggestion, photo, profile, "rotated"),
    )


def is_ignored_flip_and_quarter_turn(photo: Photo, profile: Profile, flip: bool | None, rotation: int | None) -> bool:
    """A flip combined with a quarter turn is ignored when the majority would keep the rotation but take the flip.

    Mirroring a photo that stays unrotated would mirror it along the wrong axis.
    """
    if flip is None or rotation is None:
        return False
    original_rotation = photo.rotated or 0
    original_flip = photo.flip or False
    return (
        original_flip != flip
        and abs(rotation - original_rotation) % 180 == 90
        and not can_action_be_done(PhotoRotationSuggestion, photo, profile, "rotated", rotation)
        and can_action_be_done(PhotoFlipSuggestion, photo, profile, "flip", flip)
    )


def _suggest_flip_keeping_rotation(profile: Profile, photo: Photo, flip: bool) -> SuggestionResult:
    flip_before = bool(photo.flip)
    rotated_before = photo.rotated or 0
    result = _suggest(
        "flip", flip, FLIP_SUGGESTION_POINTS, Points.FLIP_PHOTO, PhotoFlipSuggestion, photo, profile, "do_flip"
    )
    if bool(photo.flip) != flip_before and rotated_before % 180 == 90:
        # Mirroring the already rotated file reverses its quarter turn; turn it half a turn to keep the rotation.
        photo.rotated = (360 - rotated_before) % 360
        photo.do_rotate(rotated_before)
    return result


def suggest_photo_transformations(
    profile: Profile, photo: Photo, changes: TransformationChanges
) -> TransformationSuggestionResults:
    """Record the user's flip, invert and rotation suggestions; the stored image follows the majority.

    The stored ``flip`` and ``rotated`` describe the image as mirrored first, then rotated counter-clockwise, so
    they map directly to IIIF. The flip is applied before the rotation so that both refer to that order.
    """
    flip_result = None
    if changes.flip is not None:
        flip_result = _suggest_flip_keeping_rotation(profile, photo, changes.flip)
    rotation_result = None
    if changes.rotation is not None:
        rotation_result = _suggest(
            "rotated", from_iiif_rotation(changes.rotation), ROTATION_SUGGESTION_POINTS, Points.ROTATE_PHOTO,
            PhotoRotationSuggestion, photo, profile, "do_rotate",
        )
    invert_result = None
    if changes.invert is not None:
        invert_result = _suggest(
            "invert", changes.invert, INVERT_SUGGESTION_POINTS, Points.INVERT_PHOTO,
            PhotoInvertSuggestion, photo, profile, "do_invert",
        )

    return TransformationSuggestionResults(
        transformations=get_photo_transformations(photo, profile),
        flip=flip_result,
        invert=invert_result,
        rotation=rotation_result,
    )
