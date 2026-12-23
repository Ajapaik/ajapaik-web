# Ajapaik IIIF 3.0 Image Service (Cantaloupe + Nginx)

Self-hosted [Cantaloupe 5.0.7](https://cantaloupe-project.github.io/) image server providing IIIF Image API 3.0 (`level2`) behind Nginx `proxy_cache` on Intel Optane NVMe (`/media/p4800x`).

## Goals

1. **Replace `sorl-thumbnail`** (119 GB disk cache + ~1M rows / 429 MB `thumbnail_kvstore` table) without breaking existing `/photo-thumb/`, `/photo-full/`, or mobile API URLs.
2. **Stop generating pyramidal TIFFs for small images:** ~95% of Ajapaik photos are `<= 2500 px` on the longest side and are served directly from original JPEGs via native `TurboJpegProcessor`. Existing PTIFs in `/work/iiif/ajapaik` are only used for `> 2500 px` photos.
3. **Zero-downtime transition from legacy `iipsrv`:** `/iiif/work/iiif/...` stays operational in parallel until any external consumers are migrated to `/iiif/3/`, after which `iipsrv` can be retired.

## Request Flow

```text
Client -> Nginx
  ├─ /iiif/3/<id>/...         -> Nginx proxy_cache (Optane) -> Cantaloupe (127.0.0.1:8182)
  └─ /photo-thumb/<id>/...    -> Django (checks Photo & rephoto crop)
                                 -> X-Accel-Redirect: /iiif/3/<id>/...
                                 -> Nginx proxy_cache (shared key!) -> Cantaloupe
```

- `delegates.rb` resolves `<id>` via a read-only PostgreSQL query (`SELECT image, width, height, soft_deleted FROM project_photo WHERE id = ?`).
- Photos with `max(width, height) > 2500` use the PTIF when present **and** newer than or equal to the original (`File.mtime(ptif) >= File.mtime(orig)`); otherwise the original file is used directly.
- Rephoto thumbnails preserve the historical photo's aspect ratio via centered IIIF `pct:x,y,w,h` crop regions (`ajapaik/ajapaik/iiif_utils.py`).
- In-place transforms (`do_flip`, `do_invert`, `do_rotate`) append `?v=f<0|1>i<0|1>r<deg>` to the internal redirect path so Nginx immediately caches a fresh derivative. Cantaloupe's own server-side derivative/info caches are disabled to avoid double caching and stale transformed images.

## Setup & Deployment

1. **Run Cantaloupe container:**
   ```bash
   cp .env.example .env   # set AJAPAIK_DB_USER and AJAPAIK_DB_PASSWORD (read-only DB role)
   docker compose up -d --build
   ```
2. **Configure Nginx** using `nginx-iiif3.conf.example`:
   - Define `proxy_cache_path` (e.g. `/etc/nginx/conf.d/iiif-cache.conf`).
   - Add `location ^~ /iiif/3/` **before** the legacy `location ~ (/fcgi-bin/iipsrv.fcgi|iiif/)` regex block, including `proxy_cache_key "$scheme$proxy_host$uri$is_args$args";`.
   - Reload Nginx (`nginx -t && systemctl reload nginx`).
3. **Enable in Django (production `settings/local.py`):**
   ```python
   IIIF_THUMBNAILS_ENABLED = True
   ```
   Defaults to `False` in `ajapaik/settings/default.py` so local development and CI continue working without Nginx/Cantaloupe.
4. **Instant rollback:** set `IIIF_THUMBNAILS_ENABLED = False` and reload uWSGI.
