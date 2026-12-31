from dataclasses import dataclass

from django.db.models import Q, QuerySet, Sum

from ajapaik.ajapaik.models import Album, Photo, Points, Profile

LEADERBOARD_PERIODS = ("recent", "all_time")
LEADERBOARD_MAX_LIMIT = 50
# Recent activity covers this many latest point-earning actions.
RECENT_ACTION_COUNT = 5000


@dataclass(frozen=True)
class LeaderboardEntry:
    position: int
    score: int
    profile: Profile


@dataclass(frozen=True)
class LeaderboardPosition:
    position: int
    score: int


@dataclass(frozen=True)
class Leaderboard:
    entries: list[LeaderboardEntry]
    # The viewer's position; None for anonymous viewers.
    me: LeaderboardPosition | None
    album: Album | None = None


def recalculate_recent_activity_scores() -> None:
    """Set ``Profile.score_recent_activity`` to the points of each user among the latest actions."""
    recent_action_count = min(RECENT_ACTION_COUNT, Points.objects.count())
    points_by_profile_id: dict[int, int] = {}
    if recent_action_count > 0:
        oldest_recent_action_time = Points.objects.order_by("-created")[recent_action_count - 1].created
        # Points newer than the oldest recent action, so that action itself is not counted.
        recent_points = (
            Points.objects.filter(created__gt=oldest_recent_action_time)
            .values("user_id")
            .annotate(total_points=Sum("points"))
        )
        points_by_profile_id = {row["user_id"]: row["total_points"] for row in recent_points}
    recent_actors = Profile.objects.filter(pk__in=points_by_profile_id.keys())
    for profile in recent_actors:
        profile.score_recent_activity = points_by_profile_id[profile.pk]
        profile.save()
    # Reset users who no longer have any of the recent actions.
    Profile.objects.filter(score_recent_activity__gt=0).exclude(
        pk__in=[profile.pk for profile in recent_actors]
    ).update(score_recent_activity=0)


def _named_profiles() -> QuerySet[Profile]:
    # Only users with a name are listed on the general leaderboards.
    return Profile.objects.filter(first_name__isnull=False, last_name__isnull=False)


def get_general_leaderboard(period: str, viewer: Profile | None, limit: int) -> Leaderboard:
    """Top users by stored recent activity or all-time score.

    Recent activity scores are updated by the ``recalculate_recent_activity_scores`` management command.
    """
    field = "score_recent_activity" if period == "recent" else "score"
    top = (
        _named_profiles()
        .filter(**{f"{field}__gt": 0})
        .select_related("user")
        .order_by(f"-{field}", "user_id")[:limit]
    )
    entries = [
        LeaderboardEntry(position=n, score=getattr(profile, field), profile=profile)
        for n, profile in enumerate(top, start=1)
    ]
    me = None
    if viewer is not None:
        score = getattr(viewer, field)
        position = _named_profiles().filter(**{f"{field}__gt": score}).count() + 1
        me = LeaderboardPosition(position=position, score=score)
    return Leaderboard(entries=entries, me=me)


def _album_scores(album: Album) -> list[tuple[int, int]]:
    """(profile id, points) of users with points for the album's photos and their rephotos, highest first."""
    photo_ids = list(album.get_historic_photos_queryset_with_subalbums().values_list("id", flat=True))
    rephoto_ids = list(Photo.objects.filter(rephoto_of_id__in=photo_ids).values_list("id", flat=True))
    rows = (
        Points.objects.filter(
            Q(photo_id__in=photo_ids, points__gt=0)
            | (Q(photo_id__in=rephoto_ids, points__gt=0) & ~Q(action=Points.PHOTO_RECURATION))
            | Q(photo_id__in=photo_ids, album=album, action=Points.PHOTO_RECURATION)
        )
        .values("user_id")
        .annotate(total=Sum("points"))
    )
    return sorted(
        ((row["user_id"], row["total"]) for row in rows), key=lambda row: (-row[1], row[0])
    )


def get_album_leaderboard(album: Album, viewer: Profile | None, limit: int) -> Leaderboard:
    """Top users by points for the album's photos, including subalbums and rephotos."""
    scores = _album_scores(album)
    top = scores[:limit]
    profiles = Profile.objects.select_related("user").in_bulk([profile_id for profile_id, _score in top])
    entries = [
        LeaderboardEntry(position=n, score=score, profile=profiles[profile_id])
        for n, (profile_id, score) in enumerate(top, start=1)
    ]
    me = None
    if viewer is not None:
        score = dict(scores).get(viewer.pk, 0)
        position = sum(1 for _profile_id, other in scores if other > score) + 1
        me = LeaderboardPosition(position=position, score=score)
    return Leaderboard(entries=entries, me=me, album=album)
