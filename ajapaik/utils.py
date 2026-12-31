import hashlib
import os
from dataclasses import dataclass
from enum import StrEnum
from math import atan2, cos, radians, sin, sqrt
from typing import Any

from django.utils import timezone
from django.utils.translation import gettext as _


def get_etag(_request, image, _content):
    if os.path.isfile(image):
        m = hashlib.md5()
        with open(image, "rb") as f:
            m.update(f.read())
        return m.hexdigest()

    return None


def last_modified(_request, image, _content):
    from datetime import datetime

    if os.path.isfile(image):
        return datetime.fromtimestamp(os.path.getmtime(image))

    return None


# FIXME: Ugly functions, make better or import from whatever library we have anyway
def calculate_thumbnail_size(p_width, p_height, desired_longest_side):
    if p_width and p_height:
        w = float(p_width)
        h = float(p_height)
        desired_longest_side = float(desired_longest_side)
        if w > h:
            desired_width = desired_longest_side
            factor = w / desired_longest_side
            desired_height = h / factor
        else:
            desired_height = desired_longest_side
            factor = h / desired_longest_side
            desired_width = w / factor
    else:
        return 400, 300

    return int(desired_width), int(desired_height)


def calculate_thumbnail_size_max_height(p_width, p_height, desired_height):
    w = float(p_width)
    h = float(p_height)
    desired_height = float(desired_height)
    factor = h / desired_height
    desired_width = w / factor

    return int(desired_width), int(desired_height)


def convert_to_degrees(value):
    d0 = value[0][0]
    d1 = value[0][1]
    d = float(d0) / float(d1)

    m0 = value[1][0]
    m1 = value[1][1]
    m = float(m0) / float(m1)

    s0 = value[2][0]
    s1 = value[2][1]
    s = float(s0) / float(s1)

    return d + (m / 60.0) + (s / 3600.0)


def angle_diff(angle1, angle2):
    diff = angle2 - angle1
    if diff < -180:
        diff += 360
    elif diff > 180:
        diff -= 360
    return abs(diff)


def average_angle(angles):
    x = y = 0
    for e in angles:
        x += cos(radians(e))
        y += sin(radians(e))
    return atan2(y, x)


def distance_in_meters(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    lat_coeff = cos(radians((lat1 + lat2) / 2.0))
    return (2 * 6350e3 * 3.1415 / 360) * sqrt(
        (lat1 - lat2) ** 2 + ((lon1 - lon2) * lat_coeff) ** 2
    )


def most_frequent(lst: list[Any]) -> Any | None:
    if lst == []:
        return None

    counter = 0
    num = lst[0]
    uniques = list(set(lst))

    for i in uniques:
        current_frequency = lst.count(i)
        if current_frequency >= counter:
            counter = current_frequency
            num = i
    return num


def least_frequent(lst: list[Any]) -> Any | None:
    if lst == []:
        return None

    counter = None
    num = lst[0]
    uniques = list(set(lst))

    for i in uniques:
        current_frequency = lst.count(i)
        if not counter or current_frequency < counter:
            counter = current_frequency
            num = i

    return num


def can_action_be_done(model, photo, profile, key, new_value):
    new_suggestion = model(proposer=profile, photo=photo)
    setattr(new_suggestion, key, new_value)

    all_suggestions = (
        model.objects.filter(photo=photo)
        .exclude(proposer=profile)
        .order_by("proposer_id", "-created")
        .all()
        .distinct("proposer_id")
    )

    if all_suggestions is not None:
        suggestions = [new_value]

        for suggestion in all_suggestions:
            suggestions.append(getattr(suggestion, key))

        most_common_choice = most_frequent(suggestions)
        return new_value == most_common_choice
    else:
        return True


class SuggestionStatus(StrEnum):
    SAVED = "saved"
    CHANGED = "changed"
    ALREADY_SUGGESTED = "already_suggested"


@dataclass(frozen=True)
class SuggestionOutcome:
    """What recording one suggestion did; ``new_suggestion`` is unsaved and must be saved by the caller."""

    status: SuggestionStatus
    consensus_follows_suggestion: bool
    points: int
    new_suggestion: Any | None


def record_photo_suggestion(
    key, new_value, Points, score, action_type, model, photo, profile, function_name
) -> SuggestionOutcome:
    """Record the user's suggestion for a photo field and apply the majority of the users' latest suggestions.

    ``function_name`` names the Photo method that applies the value to the image, e.g. "do_flip";
    without it the field is set directly. Only the first suggestion of a user earns points.
    """
    previous_suggestion = (
        model.objects.filter(photo=photo, proposer=profile).order_by("-created").first()
    )
    if previous_suggestion and getattr(previous_suggestion, key) == new_value:
        return SuggestionOutcome(SuggestionStatus.ALREADY_SUGGESTED, True, 0, None)

    new_suggestion = model(proposer=profile, photo=photo)
    setattr(new_suggestion, key, new_value)
    consensus_follows_suggestion = True
    all_suggestions = (
        model.objects.filter(photo=photo)
        .exclude(proposer=profile)
        .order_by("proposer_id", "-created")
        .all()
        .distinct("proposer_id")
    )

    if all_suggestions:
        suggestions = [new_value]

        for suggestion in all_suggestions:
            suggestions.append(getattr(suggestion, key))

        most_common_choice = most_frequent(suggestions)
        consensus_follows_suggestion = new_value == most_common_choice
        new_value = most_common_choice

    if function_name is not None:
        old_value = getattr(photo, key)
        if function_name == "do_rotate" and (
            old_value is None or (new_value != old_value)
        ):
            getattr(photo, function_name)(new_value)

        elif (function_name != "do_rotate") and (
            (old_value or new_value is True) and old_value != new_value
        ):
            getattr(photo, function_name)()
    else:
        setattr(photo, key, new_value)
        photo.save()

    if previous_suggestion:
        return SuggestionOutcome(SuggestionStatus.CHANGED, consensus_follows_suggestion, 0, new_suggestion)

    Points(
        user=profile,
        action=action_type,
        photo=photo,
        points=score,
        created=timezone.now(),
    ).save()
    return SuggestionOutcome(SuggestionStatus.SAVED, consensus_follows_suggestion, score, new_suggestion)


def suggest_photo_edit(
    photo_suggestions,
    key,
    new_value,
    Points,
    score,
    action_type,
    model,
    photo,
    profile,
    response,
    function_name,
):
    """Legacy wrapper around ``record_photo_suggestion`` that builds one message for several suggestions."""
    was_action_successful = True
    points = 0
    SUGGESTION_ALREADY_SUGGESTED = _("You have already submitted this suggestion")
    SUGGESTION_CHANGED = _("Your suggestion has been changed")
    SUGGESTION_SAVED = _("Your suggestion has been saved")
    SUGGESTION_SAVED_BUT_CONSENSUS_NOT_AFFECTED = _(
        "Your suggestion has been saved, but previous consensus remains"
    )

    if new_value is None:
        return (
            _("You must specify a new value when making a suggestion"),
            photo_suggestions,
            was_action_successful,
            points,
        )

    outcome = record_photo_suggestion(
        key, new_value, Points, score, action_type, model, photo, profile, function_name
    )
    if outcome.status == SuggestionStatus.ALREADY_SUGGESTED:
        if (
            response != SUGGESTION_CHANGED
            and response != SUGGESTION_SAVED
            and response != SUGGESTION_SAVED_BUT_CONSENSUS_NOT_AFFECTED
        ):
            response = SUGGESTION_ALREADY_SUGGESTED
            was_action_successful = False
        return response, photo_suggestions, was_action_successful, points

    photo_suggestions.append(outcome.new_suggestion)
    if not outcome.consensus_follows_suggestion:
        response = SUGGESTION_SAVED_BUT_CONSENSUS_NOT_AFFECTED
        was_action_successful = False

    if outcome.status == SuggestionStatus.CHANGED:
        if response != SUGGESTION_SAVED_BUT_CONSENSUS_NOT_AFFECTED:
            response = SUGGESTION_CHANGED
            was_action_successful = True
    elif (
        response != SUGGESTION_CHANGED
        and response != SUGGESTION_SAVED_BUT_CONSENSUS_NOT_AFFECTED
    ):
        response = SUGGESTION_SAVED
        was_action_successful = True
        points = score

    return response, photo_suggestions, was_action_successful, points
