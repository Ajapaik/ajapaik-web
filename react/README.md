# Ajapaik React frontend

The new frontend, built incrementally to replace the legacy Django templates and jQuery. It only talks to
the backend through the v2 JSON API (`/api/v2/`).

Stack: React, TypeScript, Vite, React Router, TanStack Query, Bootstrap 5 (themed with Sass, plus CSS modules),
a typed API client generated from the OpenAPI schema, Vitest with Testing Library, oxlint, oxfmt and knip.
Packages are managed with pnpm; this `package.json` is the only one in the repository.

## Development

Start the backend (Docker) first, then:

```sh
cd react
pnpm install
pnpm dev
```

The app runs at <http://localhost:5173>. Vite proxies `/api`, `/media`, `/photo-thumb` and `/iiif` to the
backend at <http://localhost:8000>, so the browser sees a single origin and the Django session cookie works.
Set these in `react/.env.local` to change that:

- `AJAPAIK_BACKEND_URL`: the Django backend, `http://localhost:8000` by default.
- `AJAPAIK_IIIF_URL`: an IIIF image server (Cantaloupe). Without it, IIIF image URLs are served by the
  legacy `/photo-thumb/` thumbnails (400 or 1024 pixels).

## Scripts

| Command        | What it does                                                     |
| -------------- | ---------------------------------------------------------------- |
| `pnpm dev`     | Development server with hot reload                               |
| `pnpm build`   | Type check and production build into `dist/`                     |
| `pnpm test`    | Unit and component tests (`pnpm test:watch` to rerun on changes) |
| `pnpm lint`    | oxlint                                                           |
| `pnpm format`  | Format with oxfmt (`pnpm format:check` only checks)              |
| `pnpm knip`    | Find unused files, exports and dependencies                      |
| `pnpm check`   | All of the checks above; run before committing                   |
| `pnpm gen:api` | Regenerate the API client from the running backend (see below)   |

## API client

`openapi/schema.yml` is the v2 OpenAPI schema, dumped with drf-spectacular. `src/core/api/generated/` is
generated from it with `@hey-api/openapi-ts`: types for every request and response, and a function for every
endpoint. Both are committed, so the frontend builds without a backend. Do not edit them by hand.

After changing a v2 serializer or view, run `pnpm gen:api` while the `ajapaik` container is running (`AJAPAIK_CONTAINER`
overrides the name). `pnpm typecheck` then shows every place the change affects.

Fetch data in a module's `queries.ts` with TanStack Query, wrapping the generated function in
`responseData()`, which throws `ApiError` for error responses.

## Layout

```
src/
  app/              Feature modules: pages, their components and queries
    albums/         Album list (front page)
    gallery/        Photo gallery
    photo/          Photo modal
    layout/         Navigation bar and page frame
    routes.tsx      URLs of the pages
  core/             Shared code that does not belong to one feature
    api/            API client setup, query client, generated client
    components/     Reusable components: SearchBox, JustifiedGallery, Modal, Pagination, ...
    icons/          Icon imports
  test/             Test setup, fixtures and helpers
```

Add a new feature as a module under `src/app/`, for example `src/app/map/`, and its route to `routes.tsx`.
Put a component in `core/components/` once a second module needs it.

## Login

The API client sends Django's CSRF token (from the `csrftoken` cookie that `/api/v2/me/` sets) with
every write. The app has a single login modal; open it with `useLoginModal()` from `app/auth/loginContext`:

```tsx
const { requireLogin, openLogin } = useLoginModal();
// Runs at once for logged-in users; others log in first, then it runs.
requireLogin((session) => like.mutate());
openLogin({ onSuccess: (session) => navigate("/my-albums") });
```

It opens over any other modal; closing it leaves the modal below open.

## Styling

Use Bootstrap's classes and utilities first, and keep custom CSS to a minimum. `src/app/theme.scss` themes
Bootstrap with the legacy site's colours (the orange `$primary`); change Bootstrap variables there rather
than overriding its CSS. Styles that utilities cannot express go in a CSS module next to the component.
Sass stays on 1.x, because Bootstrap 5.3 does not compile with Sass 2.

## Icons

Icons are single-colour SVGs drawn with the `Icon` component, which uses a CSS mask so the icon takes the
text colour. Material icons come from `@material-symbols/svg-400`; export the ones you use from
`core/icons/material.ts`. Add custom icons from the legacy site as SVG files under `core/icons/`. Only
imported icons end up in the build.

## Tests

Tests live next to the code as `*.test.ts(x)`. Component tests render the whole app with
`renderApp(path)` and stub `fetch` with `mockApi()`, so routing, the generated client and TanStack Query run
as in the browser. Fixtures in `src/test/fixtures.ts` are typed with the generated API types, so they break
when the API changes.
