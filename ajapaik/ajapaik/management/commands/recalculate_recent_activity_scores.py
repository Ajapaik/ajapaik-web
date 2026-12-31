from django.core.management.base import BaseCommand

from ajapaik.ajapaik_leaderboard.services import recalculate_recent_activity_scores


class Command(BaseCommand):
    help = "Recalculate users' recent activity scores for the leaderboard; run periodically, e.g. from cron"

    def handle(self, *args: object, **options: object) -> None:
        recalculate_recent_activity_scores()
