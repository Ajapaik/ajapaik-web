from datetime import timedelta
import time

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import connection, transaction
from django.db.models import Exists, OuterRef, Q
from django.db.models.fields.reverse_related import (
    ManyToManyRel,
    ManyToOneRel,
    OneToOneRel,
)
from django.utils import timezone

from ajapaik.ajapaik.models import Profile
from ajapaik.ajapaik.user_middleware import get_system_reserved_usernames

PROFILE_EMPTY_TEXT_FIELDS = (
    "display_name",
    "first_name",
    "last_name",
    "fb_name",
    "fb_link",
    "fb_id",
    "fb_token",
    "fb_hometown",
    "fb_current_location",
    "fb_email",
    "fb_user_friends",
    "google_plus_id",
    "google_plus_email",
    "google_plus_link",
    "google_plus_name",
    "google_plus_token",
    "google_plus_picture",
    "preferred_language",
)

# Static SQL statements for PostgreSQL maintenance (no string formatting).
VACUUM_ANALYZE_STATEMENTS = (
    "VACUUM ANALYZE auth_user",
    "VACUUM ANALYZE project_profile",
    "VACUUM ANALYZE django_session",
)


def _empty_text_q(prefix: str, field_name: str) -> Q:
    return Q(**{f"{prefix}{field_name}__isnull": True}) | Q(
        **{f"{prefix}{field_name}": ""}
    )


def _extract_relation_descriptor(source_model, field):
    """Extract ``(model_cls, lookup_attname, db_column, label)`` for a relation field."""
    if not field.is_relation:
        return None

    # Forward M2M on User/Profile (e.g., User.groups, User.user_permissions)
    if field.many_to_many and not field.auto_created:
        through = field.remote_field.through
        attname = f"{field.m2m_field_name()}_id"
        return (
            through,
            attname,
            field.m2m_column_name(),
            f"{through._meta.label}.{attname}",
        )

    # Reverse FK / OneToOne pointing at User or Profile
    if isinstance(field, (ManyToOneRel, OneToOneRel)):
        related_model = field.related_model
        if source_model is User and related_model is Profile:
            return None
        fk_field = field.field
        return (
            related_model,
            fk_field.attname,
            fk_field.column,
            f"{related_model._meta.label}.{fk_field.attname}",
        )

    # Reverse M2M pointing at User or Profile
    if isinstance(field, ManyToManyRel):
        through = field.through
        attname = f"{field.field.m2m_reverse_field_name()}_id"
        return (
            through,
            attname,
            field.field.m2m_reverse_name(),
            f"{through._meta.label}.{attname}",
        )

    return None


def discover_user_and_profile_relations():
    """Discover all DB relations pointing to ``auth_user`` or ``project_profile``.

    Returns a deterministic list of ``(model_class, lookup_attname, label)`` tuples
    excluding the 1:1 ``User <-> Profile`` bridge itself and deduplicated by
    ``(db_table, db_column)``.
    """
    discovered = []
    seen_table_columns = set()

    for source_model in (User, Profile):
        for field in source_model._meta.get_fields():
            descriptor = _extract_relation_descriptor(source_model, field)
            if descriptor is None:
                continue
            model_cls, lookup_attname, db_column, label = descriptor
            if model_cls._meta.proxy or not model_cls._meta.managed:
                continue
            key = (model_cls._meta.db_table, db_column)
            if key in seen_table_columns:
                continue
            seen_table_columns.add(key)
            discovered.append((model_cls, lookup_attname, label))

    discovered.sort(key=lambda item: item[2])
    return discovered


def build_zero_data_user_queryset(
    min_age_days: int = 1,
    relations=None,
):
    """Return a queryset of legacy auto-created anonymous Users with zero attached data.

    Safety invariants:
    - Only targets usernames starting with ``_`` (legacy auto-generated session users).
    - Always excludes reserved system accounts (shared anonymous/bot accounts).
    - Requires empty User identity fields, non-staff, non-superuser.
    - Requires empty Profile identity/score/consent fields (or missing Profile).
    - Verifies ``NOT EXISTS`` across every FK/O2O/M2M relation referencing ``User``
      or ``Profile`` (comments, social accounts, email addresses, geotags, datings,
      likes, photos, albums, face/object annotations, suggestions, transcriptions,
      merge tokens, admin log entries, permissions, etc.).
    """
    if relations is None:
        relations = discover_user_and_profile_relations()

    reserved_usernames = get_system_reserved_usernames()
    qs = User.objects.filter(
        username__startswith="_",
        email="",
        first_name="",
        last_name="",
        is_staff=False,
        is_superuser=False,
    ).exclude(username__in=reserved_usernames)

    if min_age_days > 0:
        cutoff = timezone.now() - timedelta(days=min_age_days)
        qs = qs.filter(date_joined__lt=cutoff)

    empty_profile_q = Q(
        profile__fb_birthday__isnull=True,
        profile__score=0,
        profile__score_rephoto=0,
        profile__score_recent_activity=0,
        profile__newsletter_consent__isnull=True,
        profile__wikimedia_commons_rephoto_upload_consent__isnull=True,
    )
    for field_name in PROFILE_EMPTY_TEXT_FIELDS:
        empty_profile_q &= _empty_text_q("profile__", field_name)

    qs = qs.filter(Q(profile__isnull=True) | empty_profile_q)

    for rel_model, lookup_attname, _label in relations:
        subquery = rel_model._base_manager.filter(**{lookup_attname: OuterRef("pk")})
        qs = qs.filter(~Exists(subquery))

    return qs


class Command(BaseCommand):
    help = (
        "Safely delete legacy auto-created anonymous users (username starting with '_') "
        "that have no profile data and zero rows in any related table. "
        "Runs in dry-run mode by default; pass --apply to actually delete."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            default=False,
            help="Actually delete matching users. Without this flag, only a dry-run report is printed.",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=5000,
            help="Number of users to delete per transaction batch (default: 5000).",
        )
        parser.add_argument(
            "--min-age-days",
            type=int,
            default=1,
            help="Only target accounts older than this many days (default: 1; use 0 for no age limit).",
        )
        parser.add_argument(
            "--max-delete",
            type=int,
            default=None,
            help="Optional cap on total users deleted in a single run (useful for staged rollout).",
        )
        parser.add_argument(
            "--sleep",
            type=float,
            default=0.1,
            help="Seconds to pause between batches to reduce DB load (default: 0.1).",
        )
        parser.add_argument(
            "--vacuum",
            action="store_true",
            default=False,
            help="Run PostgreSQL VACUUM ANALYZE on auth_user, project_profile, and django_session after deletion.",
        )

    def handle(self, *args, **options):
        apply_changes = options["apply"]
        batch_size = max(1, options["batch_size"])
        min_age_days = max(0, options["min_age_days"])
        max_delete = options["max_delete"]
        sleep_seconds = max(0.0, options["sleep"])
        run_vacuum = options["vacuum"]

        relations = discover_user_and_profile_relations()
        qs = build_zero_data_user_queryset(
            min_age_days=min_age_days,
            relations=relations,
        )

        self._write_header(relations, min_age_days)

        if not apply_changes:
            self._run_dry_run(qs)
            return

        total_deleted = self._run_batched_delete(
            qs=qs,
            batch_size=batch_size,
            max_delete=max_delete,
            sleep_seconds=sleep_seconds,
        )
        self._post_delete_maintenance(total_deleted, run_vacuum)

    def _write_header(self, relations, min_age_days: int):
        total_users = User.objects.count()
        underscore_users = User.objects.filter(username__startswith="_").count()
        self.stdout.write(
            f"Total auth_user rows: {total_users:,} "
            f"(underscore-prefixed: {underscore_users:,})"
        )
        self.stdout.write(
            f"Safety checks: verifying NOT EXISTS across {len(relations)} related tables "
            f"(min_age_days={min_age_days}, reserved={sorted(get_system_reserved_usernames())})"
        )

    def _run_dry_run(self, qs):
        candidate_count = qs.count()
        sample = list(
            qs.order_by("id").values_list("id", "username", "date_joined")[:5]
        )
        self.stdout.write(
            self.style.WARNING(
                f"[DRY-RUN] Eligible zero-data anonymous users to delete: {candidate_count:,}"
            )
        )
        if sample:
            self.stdout.write("Sample candidates (id, username, date_joined):")
            for uid, uname, joined in sample:
                self.stdout.write(f"  - {uid}: {uname} ({joined})")
        self.stdout.write(
            "Re-run with --apply (and optionally --batch-size / --max-delete / --vacuum) to delete."
        )

    def _compute_batch_limit(self, batch_size: int, max_delete, total_deleted: int) -> int:
        if max_delete is None:
            return batch_size
        return min(batch_size, max(0, max_delete - total_deleted))

    def _run_batched_delete(self, qs, batch_size: int, max_delete, sleep_seconds: float) -> int:
        started = time.monotonic()
        total_deleted = 0
        batches = 0
        last_id = 0

        while True:
            limit = self._compute_batch_limit(batch_size, max_delete, total_deleted)
            if limit <= 0:
                break

            batch_ids = list(
                qs.filter(id__gt=last_id)
                .order_by("id")
                .values_list("id", flat=True)[:limit]
            )
            if not batch_ids:
                break

            last_id = batch_ids[-1]
            with transaction.atomic():
                User.objects.filter(id__in=batch_ids).delete()

            batches += 1
            total_deleted += len(batch_ids)
            elapsed = max(time.monotonic() - started, 0.001)
            rate = total_deleted / elapsed
            self.stdout.write(
                f"Batch {batches}: deleted {len(batch_ids):,} users "
                f"(cumulative={total_deleted:,}, last_id={last_id}, {rate:,.0f} users/s)"
            )

            if sleep_seconds > 0:
                time.sleep(sleep_seconds)

        elapsed_total = time.monotonic() - started
        self.stdout.write(
            self.style.SUCCESS(
                f"Done. Deleted {total_deleted:,} zero-data anonymous users in "
                f"{batches} batch(es) ({elapsed_total:.1f}s)."
            )
        )
        return total_deleted

    def _post_delete_maintenance(self, total_deleted: int, run_vacuum: bool):
        if total_deleted <= 0:
            return
        if run_vacuum:
            self._run_vacuum()
            return
        self.stdout.write(
            "Tip: reclaim disk space and refresh planner stats in PostgreSQL with:\n"
            "  VACUUM ANALYZE auth_user;\n"
            "  VACUUM ANALYZE project_profile;\n"
            "  VACUUM ANALYZE django_session;\n"
            "And clear expired sessions with: python manage.py clearsessions"
        )

    def _run_vacuum(self):
        if connection.vendor != "postgresql":
            self.stdout.write(
                f"Skipping VACUUM ANALYZE (database backend is '{connection.vendor}', not postgresql)."
            )
            return
        if connection.in_atomic_block:
            self.stdout.write(
                self.style.WARNING(
                    "Skipping VACUUM ANALYZE because connection is inside an atomic transaction block."
                )
            )
            return

        with connection.cursor() as cursor:
            for statement in VACUUM_ANALYZE_STATEMENTS:
                self.stdout.write(f"Running {statement}...")
                cursor.execute(statement)
        self.stdout.write(self.style.SUCCESS("VACUUM ANALYZE completed."))
