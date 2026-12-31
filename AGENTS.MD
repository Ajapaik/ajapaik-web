# AGENTS.md

## Project context

This is a legacy Django application using server-rendered views, Django templates, HTML, and jQuery to provide
semi-dynamic user interfaces.

The long-term architectural goal is to migrate incrementally toward:

- A Django backend exposing APIs through Django REST Framework (DRF).
- A React and TypeScript frontend consuming those APIs.
- Independently maintainable and testable backend and frontend code.
- Modern development tooling, linting, formatting, and type checking.

This is a direction, not an instruction to migrate existing code as part of unrelated tasks.

## Development principles

- Keep changes small, focused, and easy to review.
- Make the smallest reasonable change that solves the requested problem.
- Preserve existing behavior unless explicitly asked to change it.
- Follow existing project conventions.
- Use descriptive variable names that communicate their purpose. Avoid single-letter names like `c`; use `count` or `category` when that is what the variable represents.
- Avoid unrelated refactoring, cleanup, renaming, or formatting.
- Avoid introducing unnecessary abstractions.
- Do not introduce dependencies, tooling, or architectural changes without explicit approval.
- Do not modify unrelated files, even if they contain existing issues.
- Preserve existing uncommitted changes.

Prefer correctness and compatibility over modernization.

## Language and translations

- Write all code in English, including identifiers, comments, and docstrings.
- Write all user-facing text in English and mark it for translation using the project's existing translation mechanisms.
- For every new translatable string, add entries to both the English and Estonian translation catalogs.
  Use the English source text for the English entry and provide an Estonian translation for the Estonian entry.

## Protected legacy frontend files

The legacy frontend generally works, but it lacks centralized state management. Much of the UI state is implicit
in CSS classes and element visibility. Toggling classes or showing and hiding elements can expose latent race
conditions when events occur in an unexpected order. Keep authorized changes small and avoid adding more logic
that relies on DOM state or event timing.

Do not modify existing Django templates, legacy JavaScript, or HTML files unless explicitly authorized.

If a task cannot be completed without modifying these files, explain why and ask for approval before proceeding.

This restriction includes:

- Django templates.
- HTML files.
- Legacy JavaScript and jQuery code.
- Inline JavaScript within templates.
- Embedded template expressions and translation blocks.

Do not work around these restrictions by moving or rewriting the affected code elsewhere.

### Django templates

Django templates are particularly fragile. Previous automated edits have introduced regressions and unnecessary manual
work.

When template modifications are explicitly authorized:

- Modify only the necessary lines.
- Preserve translation tags, including `{% trans %}`, `{% translate %}`, `{% blocktrans %}`, and `{% blocktranslate %}`.
- Preserve translation strings, whitespace, variables, and interpolation behavior.
- Preserve template inheritance, includes, and custom template tags.
- Preserve DOM structure, IDs, classes, and data attributes relied upon by JavaScript.
- Do not automatically format templates.
- Verify template syntax and rendering where possible.

`djlint` may be introduced in the future, initially for linting rather than automatic formatting.

### Legacy JavaScript and HTML

When modifications are explicitly authorized:

- Preserve compatibility with existing Django-rendered pages.
- Preserve jQuery selectors, event handlers, and existing initialization behavior.
- Do not rewrite jQuery code into modern JavaScript or React unless requested.
- Do not perform file-wide formatting or stylistic cleanup.

## Backend and API development

Use type hints for all new Python code to prepare for a future static type checker.
Avoid complex tuple return types, especially when several values have the same type. Prefer a named type with
descriptive fields so callers don't have to rely on position. For example, a `page_params()` helper should return
a `PageParams` dataclass with fields such as `page_size`, `current_page`, and `max_page`, rather than a tuple of integers.

For explicitly requested API development, prefer Django REST Framework.

- Structure code in Django apps using these dedicated modules:
  - `serializers.py` for serializers.
  - `client.py` for clients, without business logic.
  - `service.py` for services.
  - `constants.py` for constants, including commonly used text.
  - `types.py` for custom types.
- Keep business logic independent of presentation where practical.
- Reuse existing business logic rather than duplicating it.
- Avoid unnecessary service layers or abstractions.
- Preserve authentication, authorization, validation, and transaction behavior.
- Consider backward compatibility with existing views and clients.
- Add focused tests for new or changed behavior.

Do not replace existing Django views with API endpoints unless migration is part of the requested task.

When adding API endpoints or rewriting legacy functionality as an API, avoid relying on business logic hidden
in Django model `save()` overrides. Prefer calling the required logic explicitly before or after saving, as
appropriate, and preserve existing behavior for legacy callers. Phase out complex `save()` logic incrementally:
move only the logic needed for the API work at hand, and leave unrelated overrides alone.

### Serializers and dataclasses

New API code should validate input and shape output with DRF serializers, and pass data between layers as
dataclasses rather than loose dictionaries.

- Validate all API input with a serializer. Do not read `request.data` or `request.query_params` directly in views.
- Define the request and response shapes of new endpoints explicitly, so drf-spectacular can generate an accurate
  OpenAPI schema for the future TypeScript client.
- Model service-layer inputs and results as typed dataclasses (for example `CuratorAlbumChanges` and
  `CuratorAlbumUpdateResult` in `ajapaik_curator/services.py`). Services must not depend on DRF, `request`, or
  `HttpResponse`.
- Where a serializer maps directly to a dataclass, prefer `DataclassSerializer` from `djangorestframework-dataclasses`
  (already a dependency) over duplicating fields by hand. Use `ModelSerializer` for model-backed resources and a plain
  `Serializer` only when neither fits.
- Use `snake_case` field names in new API payloads, even when the legacy endpoint uses `camelCase`.
- Do not change the response format of existing legacy views when introducing serializers or dataclasses behind them.

### Code layout

- Views, including API views, live in `views.py` modules, and serializers in `serializers.py` modules. Do not name
  modules after the feature they serve (such as `curator.py`); use the feature as a package name instead.
- v2 API code is grouped by feature inside the `api_v2` package of the Django app that hosts it:
  `<app>/api_v2/<feature>/views.py` and `<app>/api_v2/<feature>/serializers.py`, for example
  `ajapaik/api_v2/curator/views.py` and `ajapaik/api_v2/csv_import/views.py`.
- The top level of `api_v2` only holds shared API infrastructure: base classes, permissions, schema hooks, and
  URL routing.
- Business logic stays in the feature app's `services.py` (for example `ajapaik_curator/services.py`), so legacy
  views and v2 views share it.
- When a `views.py` or `serializers.py` grows too large, turn it into a package (for example `views/`) split into
  submodules named by responsibility, and re-export the public names from its `__init__.py` so imports keep
  working.

### Imports and dependency management (Python)

- Prefer module-level imports. Avoid local/function-scope imports except as a last resort to break a proven circular
  dependency.
- If a circular import appears, prefer resolving the cycle instead of adding a local import “fix”. Options to consider,
  in order:
    - Extract shared constants/types/utilities to a small, dependency-light module.
    - Use type-only imports guarded by `typing.TYPE_CHECKING` and string annotations.
    - Invert the dependency (e.g., pass collaborators as parameters, introduce an interface/abstraction) when
      reasonable.
    - Defer side-effect code (signals, registry wiring) to `apps.py` `ready()` to avoid import-time execution ordering
      problems.
    - As a last resort, keep a localized (function-scope) import with an explanatory comment. The comment must state why
      the local import is required, name the modules involved in the cycle, and, if possible, reference a tracking
      issue/TODO to remove it later. Example:
        # Local import to break ajapaik.foo -> ajapaik.bar cycle; see issue #123
        from ajapaik.bar import Thing
- Do not move heavy logic into import-time side effects. Keep module top levels light.

### ORM and template access patterns (Django)

- Check what you have; don’t dereference relations when you only need the foreign key id.
    - Prefer `obj.user_id` over `obj.user.id` in Python and templates when only the id is required (avoids implicit DB
      hits).
    - Template conditionals should use primitive fields where possible: `{% if rephoto.user_id %}` rather than
      `{% if rephoto.user %}`.
    - When passing data to JavaScript, pass ids/primitive values instead of full objects unless the object is actually
      used.
- When you do need related objects, fetch them explicitly and efficiently:
    - Use `select_related()` for single-valued relations and `prefetch_related()` for collections.
    - Avoid N+1 patterns in loops and template iterations.
- Avoid redundant defaults that trigger lookups, e.g., don’t use `{{ rephoto.user_id|default:rephoto.user.id }}` when
  `rephoto.user_id` suffices.
- Be explicit about truthiness: test for `is not None` where zero is a valid value (e.g., azimuth 0 degrees).

## Future architecture and tooling

The following tools represent the preferred future stack. They are not necessarily installed or configured in the
current project.

### Backend

- Django
- Django REST Framework
- uv
- Ruff
- pytest
- pytest-django
- drf-spectacular
- djangorestframework-dataclasses

### Frontend

- React
- TypeScript
- pnpm
- Vite
- Oxfmt
- Oxlint
- Knip
- TanStack Query

### Integration and testing

- OpenAPI-generated TypeScript types
- Vitest
- Playwright
- djLint, subject to evaluation

Do not install, configure, replace, or migrate tooling unless explicitly requested.

Use the project's existing package managers, commands, and configurations until a tooling migration is authorized.

## Migration strategy

The migration should be incremental rather than a full rewrite.

- Preserve existing functionality.
- Introduce regression tests around critical workflows.
- Introduce API endpoints for explicitly selected functionality.
- Introduce React in isolated areas where appropriate.
- Gradually replace legacy frontend functionality.
- Remove legacy code only after its replacement has been verified.

Do not initiate migration work as a side effect of another task.

## Testing and verification

- Use existing project testing tools and conventions.
- Cover every new feature with tests, including API endpoints, services, permissions, and error handling. A feature
  is not complete without them.
- Add or update focused tests when changing behavior.
- When refactoring or extracting legacy code, add tests that pin down its existing behavior before or alongside
  the change, so that coverage increases with every refactor. Prioritize critical paths and code that is moved
  into shared services.
- Run relevant tests and checks where possible.
- Do not modify unrelated code to resolve pre-existing test or lint failures.
- Do not weaken tests, validation, or security controls to make checks pass.
- Do not claim that checks passed unless they were actually executed successfully.

## Before completing a task

Review the resulting diff and ensure that:

- All changes are directly related to the requested task.
- Protected files have not been modified without authorization.
- No unrelated formatting or cleanup has been introduced.
- Existing behavior and compatibility have been preserved where required.

Summarize:

- What changed.
- Which tests or checks were performed.
- Any known limitations, risks, or unverified behavior.

When uncertain about the scope of a change, ask rather than expanding it.
