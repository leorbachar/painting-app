# Painting App

A child-friendly browser painting application for imperfect line-art sketches.
Development is currently in Phase 0: validating source-image normalization and
paint-region extraction before building the Flask application.

## Development setup

Python 3.12 is required.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip install -r requirements-dev.txt
```

Run the automated checks from the repository root:

```bash
python -m pytest
python -m ruff check .
```

## Normalize an image

The initial pipeline accepts HEIC/HEIF, JPEG, PNG, and WebP based on decoded
file content. It corrects EXIF orientation, normalizes output to RGB or RGBA,
preserves transparency, removes metadata, and writes a deterministic PNG.

```bash
PYTHONPATH=src python -m painting_app.cli normalize-image \
  assets/reference-images/Sample.heic \
  var/normalized/sample.png
```

The default limits are 50 MiB of compressed input and 40 million decoded
pixels. They can be lowered for testing or changed deliberately at deployment:

```bash
PYTHONPATH=src python -m painting_app.cli normalize-image \
  --max-file-mib 25 \
  --max-pixels 20000000 \
  input.webp output.png
```

Add the project reference image as
`assets/reference-images/Sample.heic`. Generated normalized images belong under
`var/` and are ignored by Git.

## Analyze paint regions

Region analysis runs only on a normalized PNG. It extracts visible dark lines,
creates a separate hidden barrier mask that closes small gaps, and labels
enclosed paintable areas without altering the visible line art.

```bash
PYTHONPATH=src python -m painting_app.cli analyze-regions \
  var/normalized/sample.png \
  var/analysis/sample
```

The analysis directory contains:

- `visible-lines.png`: the extracted visible line mask.
- `barrier-mask.png`: hidden fill boundaries, including inferred gap closures.
- `region-map.png`: a lossless 16-bit region-ID map; zero is not paintable.
- `regions-overlay.png`: a review image with region colors and inferred
  barriers shown in red.
- `regions.json`: processing parameters, region geometry, review signals, and a
  hash of the region-map pixels.

Thresholds are deliberately exposed for the Phase 0 reference-image study:

```bash
PYTHONPATH=src python -m painting_app.cli analyze-regions \
  --line-threshold 180 \
  --gap-close-radius 2 \
  --min-region-pixels 16 \
  var/normalized/sample.png \
  var/analysis/sample
```

These defaults are provisional until `Sample.heic` is reviewed. Increasing the
gap radius can prevent leakage but can also join regions that should remain
separate, so the diagnostic overlay must be reviewed before publishing a
sketch.

## Run the web service

The Phase 1 Flask foundation includes validated environment configuration,
structured JSON logs, request IDs, JSON error responses, reverse-proxy handling,
and `GET /health`.

For local development:

```bash
PYTHONPATH=src flask --app painting_app:create_app run \
  --host 127.0.0.1 \
  --port 5200
```

For a production-style local run:

```bash
export PAINTING_ENV=production
export PAINTING_SECRET_KEY='replace-with-at-least-32-random-characters'
export PAINTING_DATABASE_URL='sqlite:////srv/painting-app/data/painting.sqlite3'
export PAINTING_ASSET_ROOT='/srv/painting-app/assets'
export PAINTING_TEMP_ROOT='/srv/painting-app/tmp'
export PAINTING_TRUSTED_PROXY_HOPS=1
export PAINTING_LOG_LEVEL=INFO

PYTHONPATH=src gunicorn \
  --bind 127.0.0.1:5200 \
  --workers 2 \
  --access-logfile - \
  --error-logfile - \
  painting_app.wsgi:application
```

The production service deliberately fails to start unless its secret contains
at least 32 characters and exactly one trusted proxy hop is configured. Caddy
is that one trusted hop. Do not expose port 5200 publicly.

Available environment variables:

- `PAINTING_ENV`: `development`, `testing`, or `production`.
- `PAINTING_SECRET_KEY`: required strong secret in production.
- `PAINTING_DATABASE_URL`: defaults to SQLite under `var/`.
- `PAINTING_ASSET_ROOT`: absolute persistent-asset directory.
- `PAINTING_TEMP_ROOT`: separate absolute processing directory.
- `PAINTING_MAX_UPLOAD_BYTES`: positive byte limit; default 50 MiB.
- `PAINTING_TRUSTED_PROXY_HOPS`: zero locally and exactly one in production.
- `PAINTING_LOG_LEVEL`: `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`.

## Database migrations

The initial schema stores:

- localized sketch catalog entries;
- immutable, versioned processing assets and their schema version;
- stable regions belonging to one sketch version;
- session-owned painting projects; and
- immutable project revisions containing versioned editable documents.

SQLite foreign-key enforcement is enabled on every application connection.
Apply checked-in migrations before starting a new application release:

```bash
PYTHONPATH=src flask --app painting_app:create_app db upgrade
```

Inspect the current and available revisions:

```bash
PYTHONPATH=src flask --app painting_app:create_app db current
PYTHONPATH=src flask --app painting_app:create_app db history
```

Create future schema revisions only after changing the SQLAlchemy models:

```bash
PYTHONPATH=src flask --app painting_app:create_app db migrate \
  --message "Describe schema change"
```

Always review generated migrations and test both upgrade and downgrade paths.
Production deployment must back up persistent data before applying a migration.

## Localization

The painter-facing shell supports English left-to-right and Hebrew
right-to-left layouts. Locale selection follows this order:

1. the language explicitly selected by the user;
2. the browser's supported language preference; and
3. English as the fallback.

Language selection is stored in the signed session and local return paths are
preserved safely. Templates use CSS logical properties so layout direction can
change without changing artwork coordinates.

After adding or changing user-visible text, refresh and compile the catalogs:

```bash
PYTHONPATH=src pybabel extract \
  --mapping babel.cfg \
  --output-file messages.pot \
  .
PYTHONPATH=src pybabel update \
  --input-file messages.pot \
  --directory src/painting_app/translations
PYTHONPATH=src pybabel compile \
  --directory src/painting_app/translations
```

Review all Hebrew translations before compiling. The compiled `.mo` catalogs
are runtime assets and must be committed with their `.po` sources.

## Import a sketch

After applying database migrations, import a source image through the complete
normalization and region-processing pipeline:

```bash
PYTHONPATH=src flask --app painting_app:create_app import-sketch \
  assets/reference-images/Sample.heic \
  --slug sample \
  --title-en "Sample" \
  --title-he "דוגמה"
```

Optional `--line-threshold`, `--gap-close-radius`, and
`--min-region-pixels` arguments override the provisional Phase 0 processing
defaults.

An import:

- validates and normalizes the source into PNG;
- generates visible lines, hidden barriers, a 16-bit region map, diagnostics,
  and the processing manifest;
- publishes assets under `<asset-root>/<slug>/vNNNN/`;
- creates the sketch, immutable sketch version, and region records in one
  database transaction; and
- leaves the sketch in `draft` state for review.

Reimporting the same slug creates a new immutable version instead of replacing
existing assets. Failed processing rolls back database changes and removes the
unpublished version directory. A separate reviewed publication workflow will
move an approved draft into the public gallery.

## Review and publish a sketch

Review the generated files under `<asset-root>/<slug>/vNNNN/`, especially
`regions-overlay.png`. Inferred barriers appear in red and every intended
paintable area should have a distinct overlay color.

After visual review, explicitly publish the approved version:

```bash
PYTHONPATH=src flask --app painting_app:create_app publish-sketch \
  sample \
  --version 1
```

If `--version` is omitted, the latest imported version is selected. Supplying
the version explicitly is recommended for production review.

Before changing catalog visibility, publication verifies:

- normalized PNG integrity against its stored SHA-256;
- required line, barrier, overlay, region-map, and manifest files;
- image dimensions and processing-manifest schema;
- region geometry and IDs against database records; and
- lossless region-map pixel integrity against the manifest hash.

A failed audit leaves the sketch in draft state. Successful publication stores
an explicit published-version reference; importing a newer draft does not
silently change the version visible in the gallery. Only the normalized preview
and painting assets of that approved version are eligible for public delivery.

## Smart-fill painting workspace

Selecting a published gallery card opens `/paint/<slug>`. The first playable
workspace provides:

- a responsive background, paint, and transparent line-art canvas stack;
- a large touch-friendly color palette;
- region-exact smart fill using the approved hidden region map;
- freehand brush and eraser tools using mouse, touch, or stylus pointers;
- a boundary-aware brush that stays inside the region where a stroke starts,
  with an optional free-brush mode;
- three brush sizes that scale with the source artwork;
- bounded zoom, reset, and direct pan mode;
- command-based undo and redo across fills, strokes, erasures, and clears;
- confirmed clearing as one undoable action; and
- English/LTR and Hebrew/RTL controls without changing artwork coordinates.

The authoritative region asset remains the lossless 16-bit
`region-map.png`. Browsers do not expose 16-bit grayscale values reliably
through canvas APIs, so processing also creates `region-map-rgb.png`. Its red
channel stores the low byte and its green channel stores the high byte of each
region ID. Publication verifies that the browser map decodes exactly to the
authoritative map before allowing either asset to drive a public painting page.

Undo and redo are also available with the standard Ctrl/Cmd+Z,
Ctrl/Cmd+Shift+Z, and Ctrl/Cmd+Y shortcuts.

## Project persistence and recovery

The painting workspace now saves versioned editable documents containing the
chronological command history and viewport state. Anonymous ownership uses a
cryptographically random opaque identifier stored in the signed browser
session; one browser session cannot load or change another session's projects.

The browser:

- writes every change to local storage immediately;
- autosaves to the server after 1.2 seconds of inactivity;
- creates the project on the first save and adds its ID to the page URL;
- reloads the newest owned server revision when that URL is reopened;
- restores a matching unsaved local buffer after refresh or interruption;
- retries buffered changes when network connectivity returns; and
- shows saving, saved, offline, conflict, and failed-save states.

Mutation requests require a session-bound CSRF token. Server saves validate the
complete document, append an immutable revision, and require the caller's
expected current revision. A stale tab receives HTTP 409 and cannot silently
replace newer work.

The version 1 document schema supports smart fills, brush strokes, erasures,
clears, and zoom/pan state. It limits command and point counts, validates colors
and finite numeric values, rejects points outside the source canvas, and ensures
fill commands reference enabled regions from the project's immutable sketch
version.

## My paintings

`/my-paintings` lists only projects owned by the current anonymous browser
session. Each card includes a composed PNG thumbnail, last-saved time, resume
link, and confirmed delete action. Thumbnails are generated in the browser from
the background, paint, and line-art layers, then validated, stripped of
metadata, bounded to one megapixel, and stored privately by the server.

Resume pages and their painting assets require the owning session. They load the
project's exact immutable sketch version, even if an administrator later
publishes a newer version of the same sketch. Deleting a project cascades to its
revision history and removes its private thumbnail.

### Direct review checkpoint

Direct browser review becomes important as soon as `Sample.heic` is available,
imported, visually reviewed, and published. At that point, test the application
on the intended mouse and touch devices in both English and Hebrew. The most
important judgments cannot be settled by automated tests: whether inferred
boundaries match the drawing, smart fill feels predictable, brush sizes feel
appropriate, touch panning is comfortable, and the child-facing controls are
immediately understandable.
