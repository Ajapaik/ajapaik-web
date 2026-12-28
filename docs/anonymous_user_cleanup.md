# Stopping Automatic Anonymous User Creation & Cleaning Up Legacy Accounts

## 1. Problem Summary

Previously, `ajapaik.ajapaik.user_middleware.get_user(request)` auto-created a
permanent `auth_user` + `project_profile` + `django_session` row (plus called
`login()`, updating `last_login`) for **every unauthenticated request** whose
`User-Agent` did not match the hardcoded `BOT_USER_AGENTS` list.

Because almost all public read-only views (`frontpage`, `photo_slug`,
`frontpage_async_data`, album info modal, leaderboards, serializers, API views)
call `request.get_user().profile`, every cookieless crawler, AI scraper, link
previewer, or passing visitor triggered **4–5 DB writes** and left behind an
orphaned account (`_<session_id>_<3random>`).

In production this resulted in:
- **Tens of thousands of new `auth_user` / `project_profile` rows per day**
  (>2,000,000 rows accumulated, `auth_user_id_seq` approaching 100M).
- Severe bloat and lock contention on `auth_user`, `project_profile`, and
  `django_session` (to the point of blocking new user registration).
- An additional bug in `ajapaik/ajapaik/views.py` (`photo_slug`):
  `request.get_user().username != settings.BOT_USERNAME` never matched because
  `AuthBackend` prefixed bot accounts with `_bot_` (`_bot_search_engine_user`),
  so even known bots like Googlebot wrote `Photo.view_count` updates and
  `request.session.modified = True` on every `/photo/<id>/` request.
- Anonymous vandalism via unprotected mutation endpoints (e.g. photo
  rotate/flip/invert suggestions submitted under auto-created session accounts).

## 2. Solution Architecture (Backend-Only, Zero Legacy UI Churn)

### A. Single Shared Read-Only Anonymous Account (`user_middleware.py`)
- `AuthBackend.authenticate()` **no longer creates `User` rows** on passwordless
  calls. No code path can accidentally mint `_<session>_<rand>` accounts anymore.
- `get_user(request)` returns:
  - `request.user` when the visitor is authenticated, or
  - a single process-cached, inactive read-only system account
    (`ANONYMOUS_USER_USERNAME = "_ajapaik_anonymous_readonly"`, `is_active=False`,
    `email=""`, unusable password) without calling `login()` or touching
    `request.session`.
- `request.user` stays Django's standard `AnonymousUser` for unauthenticated
  visitors (`request.user.is_authenticated == False`).
- All ~60 existing read-only views calling `request.get_user().profile` continue
  working without template/frontend changes, while issuing **0 DB writes** on
  anonymous `GET` requests.
- `Profile.save()` additionally blocks any accidental updates to the shared
  read-only anonymous profile (defense-in-depth, zero extra queries on normal
  users).

### B. Mutation View Guards & Bot View-Count Fix
- `ajapaik/ajapaik/decorators.py` adds `registered_api_login_required` and
  `require_registered_user_response` (HTTP `401` JSON) and strengthens
  `_is_registered_user()` to require `user.is_active`.
- Write endpoints that previously relied on `request.get_user().profile` without
  auth now require a registered user, preventing writes to the shared anonymous
  profile and closing legacy anonymous vandalism vectors (`PhotoAppliedOperations`,
  `PhotoSuggestion`, `UserSettings`, `ChangeProfileDisplayName`, `Transcriptions`,
  `SubmitSimilarPhotos`, `update_like_state`, `submit_dating`, `geotag_add`,
  `geotag_confirm`, `difficulty_feedback`, face/object annotation mutations,
  curator mutations, uploads, and `/me/`).
- `photo_slug` now uses case-insensitive `is_bot_request(request)` (with updated
  `BOT_USER_AGENTS` including modern AI crawlers) and only updates
  `view_count` / `user_view_array` when the visitor is not a bot and already has
  an authenticated user or active session — eliminating session/DB writes from
  cookieless crawlers.

### C. Safe, Batched Cleanup Command (`delete_zero_data_users`)
`ajapaik/ajapaik/management/commands/delete_zero_data_users.py` replaces the
previous slow row-by-row loop (`each.user.delete()` with broken `OFFSET`
pagination and incomplete FK checks):

- **Dry-run by default**; requires `--apply` to delete.
- Targets only legacy underscore-prefixed accounts (`username__startswith="_"`)
  with empty identity/profile fields, zero scores, `is_staff=False`,
  `is_superuser=False`, older than `--min-age-days` (default: `1`), and always
  excludes reserved system accounts (`_ajapaik_anonymous_readonly`,
  `_bot_search_engine_user`, `search_engine_user`).
- **Dynamically discovers every FK, OneToOne, and M2M relation** pointing to
  `auth_user` or `project_profile` via Django `_meta.get_fields()` (including
  comments, `allauth` `SocialAccount`/`EmailAddress`, geotags, datings, likes,
  face/object annotations, flip/invert/rotate/scene suggestions, transcriptions,
  similarities, merge tokens, admin logs, groups, and permissions) and enforces
  `NOT EXISTS` across all of them.
- Uses **keyset pagination** (`id__gt=last_id`, `ORDER BY id`) and batched
  `User.objects.filter(id__in=batch_ids).delete()` inside short transactions,
  with configurable `--batch-size`, `--max-delete`, `--sleep`, and optional
  `--vacuum`.

## 3. Production Rollout Runbook

1. **Deploy this branch** (no database migrations are required).
2. **Verify no new anonymous users are created:**
   ```bash
   # Check count twice, ~5 minutes apart, while public traffic hits / and /photo/<id>/
   psql -d rephoto_production -c "SELECT count(*) FROM auth_user WHERE username LIKE '\_%';"
   ```
   The count should increase by at most `1` (the single `_ajapaik_anonymous_readonly` row), then stay completely flat.
3. **Run dry-run audit of legacy zero-data accounts:**
   ```bash
   python manage.py delete_zero_data_users
   ```
4. **Staged test deletion (e.g., first 20,000 rows):**
   ```bash
   python manage.py delete_zero_data_users --apply --batch-size 5000 --max-delete 20000 --sleep 0.2
   ```
5. **Full cleanup of legacy backlog + VACUUM ANALYZE:**
   ```bash
   python manage.py delete_zero_data_users --apply --batch-size 5000 --sleep 0.1 --vacuum
   python manage.py clearsessions
   ```
6. *(Optional)* If you want to reclaim physical disk space on `auth_user` /
   `project_profile` after deleting >90% of rows (once the backlog is gone),
   schedule a short maintenance window for `VACUUM FULL ANALYZE` or `pg_repack`
   on `auth_user`, `project_profile`, and `django_session`.

## 4. Future Cleanup (New API / React)

Once legacy Django views are replaced by the new API and React frontend:
- Stop calling `request.get_user()` in new endpoints; use standard Django
  `request.user` (`AnonymousUser` when unauthenticated).
- Once the last legacy view calling `request.get_user()` is retired,
  `UserMiddleware` and `_ajapaik_anonymous_readonly` can be removed completely.
