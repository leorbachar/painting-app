# Phased Implementation Plan

## Delivery principles

- Validate open-boundary region behavior before investing in secondary effects.
- Keep the visible line art, paint document, and hidden region map separate.
- Store editable commands and region assignments, not only flattened pictures.
- Put deterministic image processing behind fixtures and regression tests.
- Treat English left-to-right and Hebrew right-to-left behavior as foundational
  requirements, not a final translation pass.
- Keep local development and production operation compatible with a headless
  Unix server and avoid dependencies on desktop-only image utilities.
- Finish each phase with a demonstrable vertical slice and a documented command
  that works from a clean checkout.

## Phase 0: Reference analysis and technical spike

**Objective:** Remove the largest technical uncertainty: whether the supplied
sketch can be converted into stable, intuitive regions.

**Work**

- Add `Sample.heic` under `assets/reference-images/` and record its dimensions,
  color profile, orientation, background variation, line widths, and major gaps.
- Define the initial accepted input formats, including HEIC/HEIF, JPEG, PNG, and
  WebP, and detect them from decoded content rather than trusting filenames.
- Select deliberately constrained runtime dependencies and build a headless
  conversion pipeline that applies image orientation, converts color data to a
  defined RGB/RGBA color space, preserves transparency where applicable, strips
  metadata, and writes a deterministic PNG working image.
- Reject unsupported, corrupt, oversized, decompression-bomb, and excessively
  large-dimension inputs before region processing.
- Prototype grayscale normalization, adaptive line extraction, small-gap
  closing, connected components, and lossless region-map generation.
- Produce debug overlays showing visible lines, inferred barriers, region IDs,
  edge-connected areas, and suspicious regions.
- Define reference device/browser targets and measure fill and rendering costs.

**Deliverables**

- A repeatable command that converts each supported input format to normalized
  PNG and processes the normalized reference image.
- Conversion fixtures covering supported formats, orientation, transparency,
  invalid content, and resource limits.
- Checked-in test fixtures small enough for the repository.
- A short analysis report containing chosen thresholds and known ambiguities.
- A go/no-go decision on automatic preprocessing plus manual correction.

**Exit criteria**

- Equivalent supported-format inputs produce equivalent normalized PNG pixels
  within documented color-management tolerances.
- Every intended fill region in the reference sketch is identified or its
  required manual barrier is documented.
- Clicking each approved region produces no unintended leakage.
- Processing the same source and parameters produces identical region assets.

## Phase 1: Application foundation

**Objective:** Establish a tested Flask application and durable domain model.

**Work**

- Create an application factory, configuration profiles, error handling, and
  structured logging under `src/`.
- Define environment-based Unix configuration for database, persistent assets,
  temporary processing files, upload limits, secrets, and trusted proxy use.
- Add deliberately pinned Flask, database, migration, and image dependencies.
- Model sketches, sketch versions, regions, projects, and project revisions.
- Establish locale negotiation and a translation catalog for English and Hebrew.
- Configure a Unicode font stack with verified Hebrew and Latin glyph coverage.
- Use direction-aware templates and CSS logical properties from the first page.
- Add database migrations and seed a processed reference sketch.
- Establish pytest fixtures, service tests, route tests, and static checks.
- Document installation, configuration, launch, migration, and test commands in
  `README.md`.
- Verify image decoding and processing in a headless Unix environment.

**Deliverables**

- Runnable local application with a health endpoint and database migration.
- Initial schema with explicit project-document and asset schema versions.
- Continuous test command covering configuration and model behavior.

**Exit criteria**

- A clean checkout can be installed, migrated, tested, and launched using the
  documented commands.
- Invalid configuration fails clearly rather than starting insecurely.
- The application runs under an unprivileged Unix account with access only to
  its configured writable data and temporary directories.

## Phase 2: Sketch gallery and painting MVP

**Objective:** Deliver the first child-usable, unsaved painting experience.

**Work**

- Build a responsive gallery and painting page.
- Implement an in-context English/Hebrew language switcher that preserves
  painting state and remembers the user's preference.
- Implement layered browser canvases for source/background, paint, effects,
  line art, and region hit-testing.
- Add palette selection, three brush sizes, eraser, smart fill, clear, undo,
  redo, zoom, and pan.
- Normalize mouse, touch, and stylus input through pointer events.
- Render region colors from exact region IDs rather than browser flood fill.
- Add accessible labels, visible active states, focus behavior, and large touch
  targets.
- Translate painter-facing content and verify toolbar order, icons, dialogs,
  focus flow, and mixed-direction text in both layout directions.
- Keep the artwork canvas and direction-independent painting mathematics
  unchanged when the surrounding interface direction changes.

**Deliverables**

- A painter can open the reference sketch and paint it in a browser.
- Unit tests cover command history, coordinate conversion, region lookup, and
  fill rendering.
- Browser-level smoke tests cover the primary painting workflow.

**Exit criteria**

- The core acceptance workflow works with both mouse and touch input.
- Smart fill does not cross any approved boundary in the reference sketch.
- Undo and redo faithfully restore all MVP action types.
- Interaction meets the Phase 0 performance targets on the reference device.
- Gallery and painting acceptance tests pass in English/LTR and Hebrew/RTL, and
  changing locale does not reset the painting or command history.

## Phase 3: Project persistence and session recovery

**Objective:** Preserve editable work safely across sessions and interruptions.

**Work**

- Define and validate a versioned project-document JSON schema.
- Implement anonymous session ownership using an opaque, secure identifier.
- Add create, load, optimistic-revision save, list, and delete project APIs.
- Autosave after idle periods and important actions without blocking drawing.
- Buffer unsaved changes in browser storage and retry after reconnecting.
- Generate project thumbnails and display save/offline/error states.
- Add explicit migration handling for document-schema changes.
- Localize project status messages and format dates and numbers by locale while
  keeping API timestamps and persisted identifiers locale-neutral.

**Deliverables**

- “My paintings” view with resume and delete actions.
- Autosave, local recovery, and conflict detection.
- Authorization, concurrency, malformed-document, and recovery tests.

**Exit criteria**

- Closing and reopening restores an equivalent editable project.
- Simulated timeouts and server failures do not corrupt the last durable save.
- Stale revisions cannot silently replace newer work.
- Cross-session project access tests are denied.

## Phase 4: Administrator sketch-preparation workflow

**Objective:** Make adding imperfect sketches reliable without developer work.

**Work**

- Add authenticated administrator access and upload validation.
- Normalize orientation and format, strip metadata, and run the Phase 0 image
  processing pipeline asynchronously or outside the request transaction.
- Build an inspection view with region overlays and warnings for tiny, large,
  ambiguous, and canvas-edge-connected regions.
- Store localized sketch titles, descriptions, tags, palette names, and region
  labels with defined English/Hebrew fallback behavior.
- Translate the complete administrator upload, review, correction, publication,
  and error workflow.
- Implement invisible barrier drawing plus split, merge, disable, and rename
  operations.
- Add draft, processed, reviewed, published, and failed states.
- Version every processing result and protect assets referenced by projects.

**Deliverables**

- End-to-end import, correction, preview, and publish workflow.
- Processing diagnostics suitable for troubleshooting a failed import.
- Security and regression tests using several representative sketch fixtures.

**Exit criteria**

- An administrator can prepare and publish the reference image without editing
  source code or raw metadata.
- Unsupported, oversized, corrupt, and deceptive uploads fail safely.
- Republishing a new version does not break existing projects.

## Phase 5: Guided coloring and auto-color

**Objective:** Add optional inspiration while preserving creative control.

**Work**

- Let administrators attach suggested colors and curated palettes to sketches
  or regions.
- Represent region adjacency to avoid accidental same-color collisions where a
  palette offers alternatives.
- Add optional region suggestions and theme palettes.
- Provide English and Hebrew palette, theme, and suggestion labels.
- Add deterministic auto-coloring with a preview/apply interaction.
- Treat auto-color as one reversible history command.
- Test palette behavior with regions that are disabled, already colored, or
  manually overridden.

**Deliverables**

- Suggested palette panel and reversible auto-color action.
- At least three curated themes for the reference sketch.

**Exit criteria**

- Suggestions never prevent manual color selection.
- Auto-color can be previewed, applied, undone once, and redone once.
- Repeating the same theme and seed produces the same result.

## Phase 6: Artistic tools and treatments

**Objective:** Expand creative expression without weakening editability or
performance.

**Work**

- Add boundary-aware and unrestricted brush modes.
- Add a small, tested set of treatments such as crayon, marker, watercolor,
  chalk, and pattern fill.
- Store effect parameters rather than permanently baking them into source art.
- Add whole-picture adjustments such as warmth, saturation, and brightness.
- Establish graceful quality reduction for slower devices.

**Deliverables**

- Reversible treatment controls and effect-aware project persistence.
- Visual regression fixtures for representative browsers.

**Exit criteria**

- Effects survive save/reload and are individually reversible.
- Painting remains within agreed interaction latency on reference devices.
- Export closely matches the editing preview at full working resolution.

## Phase 7: Export, accessibility, and production hardening

**Objective:** Prepare the application for a limited production release.

**Work**

- Add full-resolution PNG and print-friendly composition paths.
- Verify export filenames and download/print flows with Hebrew, English, and
  mixed-language project titles; keep UI text out of the artwork bitmap.
- Audit keyboard access, focus, labels, touch targets, zoom, contrast, and
  reduced-motion behavior against WCAG 2.2 AA.
- Audit bidirectional text isolation, RTL reading/focus order, mirrored layout,
  unmirrored semantic controls, translated accessible names, and Hebrew font
  rendering across supported browsers and platforms.
- Add rate limits, request size limits, secure headers, CSRF protection where
  applicable, backup/restore procedures, and retention controls.
- Package production operation around a WSGI server and provide a Unix service
  definition with restart policy, graceful shutdown, and environment loading.
- Run Gunicorn on `127.0.0.1:5200` so the application is reachable only through
  the local reverse proxy; confirm the port is still unused during deployment.
- Add `paint.italiancomics.club` to `/etc/caddy/Caddyfile`, proxy it to
  `127.0.0.1:5200`, and match the existing Caddy configuration for Zstandard
  and gzip compression, HSTS, referrer policy, content-type protection,
  same-origin framing, and permissions policy.
- Configure Flask to trust exactly one reverse-proxy hop and verify HTTPS-aware
  URL generation, secure cookies, redirects, and client-address handling.
- Configure application and proxy upload limits and timeouts deliberately for
  supported HEIC, JPEG, and PNG inputs rather than relying on implicit defaults.
- Create or verify the DNS `A` record for `paint.italiancomics.club`; add an
  `AAAA` record only when working IPv6 routing to the server has been confirmed.
- Validate and format the complete Caddy configuration before reloading it, then
  verify automatic TLS issuance and the public health endpoint without
  interrupting the other proxied applications.
- Define the Unix directory layout and least-privilege ownership for releases,
  persistent data, generated assets, uploads, temporary files, and logs.
- Run the service as a dedicated unprivileged user with write access limited to
  the database, persistent assets, exports, and processing temporary directory.
- Add an atomic deployment procedure that runs preflight checks and database
  migrations, preserves persistent data, and supports rollback to the previous
  application release when schema compatibility permits.
- Add log rotation or service-journal integration and verify that logs exclude
  secrets, session tokens, and artwork content.
- Exercise dependency, upload, authorization, and metadata-stripping checks.
- Add performance budgets, browser coverage, monitoring, and structured error
  reporting that excludes artwork and personal data.
- Conduct observed usability sessions with adults and children under appropriate
  consent and safeguarding procedures.

**Deliverables**

- Release checklist, deployment documentation, backup/restore runbook, and
  privacy/retention documentation.
- Unix service and reverse-proxy examples plus install, upgrade, rollback,
  permissions, log-inspection, and disaster-recovery instructions.
- A production systemd unit, Gunicorn configuration, and a Caddy site block for
  `paint.italiancomics.club`.
- Accessibility and usability findings with resolved launch blockers.
- Reviewed English and Hebrew translation catalogs with no untranslated
  production strings.

**Exit criteria**

- All core acceptance scenarios in `REQUIREMENTS.md` pass.
- All painter and administrator workflows pass independently in English/LTR and
  Hebrew/RTL, including runtime switching and mixed-direction content.
- No unresolved high-severity accessibility, security, privacy, or data-loss
  findings remain.
- Backup restoration and project export are verified in the release environment.
- `caddy validate --config /etc/caddy/Caddyfile` succeeds, Caddy reloads without
  disrupting existing sites, and `https://paint.italiancomics.club/health`
  returns a successful response through Caddy.
- Reboot, service restart, graceful deployment, failed migration, disk-full, and
  temporary-directory cleanup scenarios have documented and tested outcomes.

## Phase 8: Post-launch options

Only prioritize these after observing real usage:

- Parent-managed accounts and multiple child profiles, following a privacy and
  safeguarding review.
- Server-backed synchronization across devices.
- Additional sketch packs and localization.
- More advanced palette extraction from colored reference images.
- Carefully evaluated semantic or AI-assisted coloring suggestions.
- Moderated sharing or collaboration, if there is a justified need and a
  complete child-safety design.

## Cross-phase test strategy

- **Unit tests:** region operations, document validation, history commands,
  authorization policies, and color assignment.
- **Golden-image tests:** line extraction, gap closing, region maps, composition,
  and export. Store small lossless fixtures and review intentional changes.
- **Service/route tests:** uploads, project revisions, publication states, and
  access boundaries.
- **Browser tests:** mouse/touch painting, undo/redo, autosave/reload, offline
  recovery, administrator correction, export, locale switching, and full
  English/LTR and Hebrew/RTL workflow coverage.
- **Localization tests:** translation-key completeness, plural and variable
  interpolation, fallback behavior, bidirectional text isolation, localized
  metadata, and detection of hard-coded user-visible strings.
- **Manual checks:** stylus feel, ambiguous regions, screen-reader operation,
  tablet layouts, print output, Hebrew font rendering, mixed-direction content,
  and child usability in each supported language.

Each bug involving leakage, lost work, authorization, or export mismatch must
gain a focused regression test.

## Suggested release slices

- **Technical proof:** Phase 0.
- **Internal playable demo:** Phases 1-2.
- **Persistent alpha:** Phase 3.
- **Content-authoring beta:** Phase 4.
- **Feature-complete beta:** Phases 5-6.
- **Limited production release:** Phase 7.

The phases are deliberately sequential around data formats and region quality.
Within a phase, frontend, backend, image-processing, and test tasks can proceed
in parallel once their interfaces and fixtures are agreed.
