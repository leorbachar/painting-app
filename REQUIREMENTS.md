# Painting Application Requirements

## 1. Purpose

Build a child-friendly web application in which a user selects a line-art
sketch, colors it with touch or pointer tools, saves progress automatically,
and resumes the work in a later session. The application must support sketches
whose visible lines do not form completely closed regions.

The initial product is a Flask application with an in-browser painting canvas.
Flask owns the sketch catalog, project persistence, image preparation, and
exports; interactive drawing runs locally in the browser for low latency.

## 2. Product goals

- Make painting understandable without written instructions for a young child.
- Prevent unintended paint leakage through small gaps in line art.
- Preserve editable work across sessions instead of saving only flat images.
- Work well with a mouse, stylus, and touch screen.
- Let a child explore freely while offering optional color assistance.
- Give an administrator a reliable way to prepare imperfect sketches.

## 3. Initial assumptions

- Python 3.12 and Flask will be used on the server.
- Development and production deployment target a Unix-like server. Application
  behavior must not depend on a desktop environment or graphical server tools.
- The first deployment can use SQLite and local file storage.
- A modern browser with JavaScript and HTML canvas support is required.
- Source images may include HEIC/HEIF, JPEG, PNG, and WebP. Every accepted source
  is decoded and normalized to a deterministic PNG working image before line
  extraction or region processing.
- English and Hebrew are fully supported interface languages. English uses a
  left-to-right layout and Hebrew uses a right-to-left layout. Interface text
  must not be embedded into saved artwork.
- The supplied `Sample.heic` must be added to `assets/reference-images/` before
  image-specific thresholds and region quality can be validated.

## 4. User roles

### Painter

A child or accompanying adult who browses sketches, creates paintings, resumes
them, exports them, and optionally uses suggestions or automatic coloring.

### Sketch administrator

An authorized adult who imports sketches, reviews detected regions, corrects
ambiguous boundaries, configures palettes, and publishes sketches.

## 5. Functional requirements

Requirements are labeled for traceability. Priorities are Must, Should, or
Could for the first production release.

### Sketch catalog

- **FR-001 (Must):** Display published sketches as a gallery with thumbnails.
- **FR-002 (Must):** Open a sketch in a new or existing painting project.
- **FR-003 (Must):** Keep unpublished sketches out of the painter-facing
  gallery.
- **FR-004 (Should):** Filter sketches by simple administrator-defined tags.

### Painting workspace

- **FR-010 (Must):** Provide a palette, brush, eraser, smart fill, undo, redo,
  clear, zoom, and pan.
- **FR-011 (Must):** Accept mouse, touch, and stylus pointer input.
- **FR-012 (Must):** Render paint beneath line art so outlines remain visible.
- **FR-013 (Must):** Offer at least three plainly distinguishable brush sizes.
- **FR-014 (Must):** Show the currently selected tool and color without relying
  on color alone.
- **FR-015 (Must):** Confine smart fill to the intended prepared region even
  when the visible outline has a small opening.
- **FR-016 (Should):** Provide a boundary-aware brush mode that clips strokes
  to the region where the stroke began.
- **FR-017 (Should):** Provide an unrestricted brush mode for free painting.
- **FR-018 (Should):** Support keyboard shortcuts for undo and redo.
- **FR-019 (Could):** Provide crayon, marker, watercolor, chalk, and pattern
  treatments as reversible settings.

### Undo and recovery

- **FR-020 (Must):** Undo and redo fills, strokes, erasures, clears, automatic
  coloring, and effect changes.
- **FR-021 (Must):** Ask for confirmation before clearing substantial work.
- **FR-022 (Should):** Recover the most recent locally buffered edits after an
  interrupted connection or accidental browser refresh.

### Saving and projects

- **FR-030 (Must):** Autosave an edited project after a short idle interval and
  after major actions.
- **FR-031 (Must):** Restore region colors, brush strokes, effects, and canvas
  state when a project is reopened.
- **FR-032 (Must):** Display saved projects with a thumbnail and last-modified
  time.
- **FR-033 (Must):** Prevent one user or anonymous session from reading or
  changing another user's projects.
- **FR-034 (Should):** Indicate saving, saved, offline, and failed-save states.
- **FR-035 (Should):** Retain compatibility with projects created from earlier
  processing versions or provide an explicit migration path.

### Export

- **FR-040 (Must):** Export the composed artwork as a PNG without hidden region
  data or editing metadata.
- **FR-041 (Must):** Preserve the original aspect ratio and offer an export at
  the source working resolution.
- **FR-042 (Should):** Provide a print-friendly export with a white background.

### Color assistance

- **FR-050 (Should):** Show an optional curated palette for each sketch.
- **FR-051 (Should):** Suggest a color for a selected region without implying
  that other choices are wrong.
- **FR-052 (Should):** Automatically color all eligible regions with a curated
  or harmonious palette.
- **FR-053 (Must):** Make automatic coloring a single undoable action and never
  overwrite saved work without user confirmation.
- **FR-054 (Could):** Offer multiple themes such as pastel, vivid, warm, and
  cool.

### Language and localization

- **FR-055 (Must):** Provide complete English and Hebrew translations for all
  painter-facing and administrator-facing interface text.
- **FR-056 (Must):** Let users switch languages without losing edits or leaving
  the current painting.
- **FR-057 (Must):** Render the Hebrew interface right-to-left and the English
  interface left-to-right, including navigation, dialogs, forms, toolbars, and
  status messages.
- **FR-058 (Must):** Preserve conventional direction for controls where meaning
  must not be mirrored, including artwork, color wheels, drawing coordinates,
  media content, and undo/redo semantics.
- **FR-059 (Must):** Support localized sketch titles, descriptions, tags,
  palette names, treatment names, validation messages, and administrative
  workflow states, with an explicit fallback when a translation is missing.
- **FR-059A (Must):** Correctly display mixed Hebrew and English content,
  numbers, dates, filenames, and punctuation without ambiguous ordering.
- **FR-059B (Should):** Remember the selected language for subsequent visits
  while allowing it to be changed at any time.

### Sketch ingestion and preparation

- **FR-060 (Must):** Accept HEIC/HEIF, JPEG, PNG, and WebP administrator uploads
  and validate their detected format, size, dimensions, and decoded content
  without trusting the filename or declared media type.
- **FR-061 (Must):** Apply image orientation, normalize color data to a defined
  RGB/RGBA color space, preserve transparency where applicable, strip metadata,
  and produce a deterministic PNG working image before any line or region
  processing.
- **FR-062 (Must):** Extract a transparent line-art layer and generate a hidden
  region-ID map.
- **FR-063 (Must):** Close small gaps for region detection without visibly
  altering the published line art.
- **FR-064 (Must):** Let an administrator inspect every detected paintable
  region before publishing.
- **FR-065 (Must):** Let an administrator add invisible barriers and split,
  merge, disable, or rename regions.
- **FR-066 (Must):** Version processed assets so existing projects retain a
  defined relationship to the sketch version used to create them.
- **FR-067 (Should):** Flag suspiciously large, small, or edge-connected regions
  for review.

## 6. Data requirements

At minimum, persist the following entities:

- **Sketch:** identity, title, tags, publication state, source metadata, active
  processing version, localized title/description/tag values, and timestamps.
- **Sketch version:** dimensions, line-art asset, preview, region map, region
  metadata, processing parameters, and checksum.
- **Region:** stable identifier, editable label, enabled state, adjacency data,
  and optional suggested colors.
- **Project:** owner or anonymous-session identity, sketch version, editable
  document version, thumbnail, timestamps, and save revision.
- **Project document:** region color assignments, ordered brush/eraser actions,
  effect configuration, and canvas transform where appropriate.

Region maps must use lossless storage. IDs must not be stored in a format whose
compression can alter pixel values.

## 7. Non-functional requirements

### Performance

- **NFR-001:** Painting feedback should normally appear within 50 ms of pointer
  movement on the supported reference device.
- **NFR-002:** Smart fill should normally appear within 150 ms after selection
  for a 2048-by-2048 working canvas.
- **NFR-003:** The initial painting workspace should become usable within three
  seconds on a typical broadband connection, excluding unusually large imports.
- **NFR-004:** Autosaving must not visibly interrupt drawing.

### Reliability and data integrity

- **NFR-010:** Saves must use revision checks or equivalent conflict detection
  to avoid silently replacing newer work.
- **NFR-011:** A failed save must leave the last successfully saved project
  readable and must retain a retryable local copy where browser storage permits.
- **NFR-012:** Generated assets must be reproducible from the source image and
  stored processing parameters.

### Accessibility and usability

- **NFR-020:** Interactive controls must meet WCAG 2.2 AA target sizing,
  contrast, labeling, focus, and keyboard requirements where applicable.
- **NFR-021:** Tool states and errors must not be communicated by color alone.
- **NFR-022:** Primary painting controls must remain usable at narrow tablet
  widths and at 200% browser zoom.
- **NFR-023:** Destructive actions must be difficult to trigger accidentally and
  easy to undo when possible.
- **NFR-024:** Hebrew and English interfaces must provide equivalent features,
  information, validation, accessible names, and error recovery.
- **NFR-025:** The application must use a Unicode font stack with complete,
  legible Hebrew and Latin coverage and must not rely on manually reversed text.
- **NFR-026:** Layout must use direction-aware logical properties so supported
  pages work correctly in both left-to-right and right-to-left modes.

### Privacy and security

- **NFR-030:** Collect no personal information from a child in the initial
  anonymous-session release.
- **NFR-031:** Treat uploaded images and project documents as untrusted input.
- **NFR-032:** Enforce authorization for project and administration endpoints on
  the server, regardless of client controls.
- **NFR-033:** Use randomized stored filenames and never use an upload's original
  name as a filesystem path.
- **NFR-034:** Strip unnecessary image metadata from published assets and
  exports.
- **NFR-035:** Define retention and deletion behavior before enabling named child
  profiles or cloud deployment.

### Maintainability

- **NFR-040:** Public Python functions must have type hints and non-obvious
  behavior must have concise documentation.
- **NFR-041:** Region processing must be isolated from Flask routes and testable
  with fixture images.
- **NFR-042:** Saved document and processed-sketch formats must include explicit
  schema versions.

### Unix deployment and operations

- **NFR-050:** The production application must run as an unprivileged Unix
  service account and must not require root privileges during normal operation.
- **NFR-051:** Serve Flask through a production WSGI server behind a reverse
  proxy; the Flask development server must not be used in production.
- **NFR-052:** Read deployment-specific configuration and secrets from the
  environment or protected server configuration rather than committed files.
- **NFR-053:** Keep application code, uploaded sources, generated sketch assets,
  project data, logs, and temporary files in explicitly configured locations
  with least-privilege Unix ownership and permissions.
- **NFR-054:** Store persistent data outside directories replaced by application
  deployments and define safe permissions for every writable directory.
- **NFR-055:** Write operational logs to standard output/error or an explicitly
  configured log destination suitable for Unix service supervision and
  rotation. Logs must not contain artwork, secrets, or session tokens.
- **NFR-056:** Provide health and readiness checks suitable for a reverse proxy
  and service monitor.
- **NFR-057:** Application shutdown and restart must preserve completed saves,
  reject or finish in-flight writes safely, and leave the database consistent.
- **NFR-058:** Provide documented Unix procedures for installation, migrations,
  service start/stop/restart, log inspection, backup, restore, rollback, and
  temporary-file cleanup.
- **NFR-059:** Terminate HTTPS at the reverse proxy or another documented trusted
  layer and configure secure forwarding, cookie, request-size, and timeout
  behavior.

## 8. Core acceptance scenarios

1. A painter selects a published sketch, fills several regions, draws and
   erases a stroke, undoes and redoes changes, closes the browser, and later
   restores an equivalent editable project.
2. Filling a prepared open-boundary region in the reference sketch colors only
   the region approved by the administrator.
3. A failed network save is clearly reported; drawing continues; reconnecting
   saves without losing edits or silently replacing newer work.
4. Auto-coloring can be applied and reversed with one undo operation.
5. Export produces a correctly sized PNG with paint beneath the original line
   art and no region-map artifacts.
6. An administrator imports a supported image, reviews detected regions, adds
   an invisible barrier, publishes it, and successfully paints the corrected
   region from the public workspace.
7. An unauthorized request cannot retrieve or modify another project or access
   sketch-preparation operations.
8. A painter changes from English to Hebrew and back while editing; the layout
   direction changes correctly and no paint, history, or unsaved work is lost.
9. Gallery, painting, project recovery, export, and administrator workflows
   complete successfully in both languages, including mixed Hebrew/English
   titles and validation errors.

## 9. Initial scope boundaries

The first release does not require real-time collaboration, public sharing,
social features, generative image creation, native mobile applications,
subscription billing, or automated semantic recognition of every object in a
sketch. Named child accounts and AI-generated recommendations require a separate
privacy and safeguarding review before implementation.
