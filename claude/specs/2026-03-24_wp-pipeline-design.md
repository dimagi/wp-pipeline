# WordPress Content Pipeline — Design Spec

**Date:** 2026-03-24
**Status:** Approved
**Scope:** Repeating publish workflow from Figma + Markdown spec + Flickr → WordPress pages via REST API

---

## Overview

A template-driven pipeline that publishes WordPress pages from three content sources: Figma (design, layout, assets), a per-update Markdown spec file (content overrides, asset references, accessibility details), and Flickr (photography). Pages are built as Gutenberg block markup and published via the WordPress REST API, defaulting to draft status for human review before going live.

---

## Goals

- Remove dependency on Divi Builder for new pages
- Enable a repeating, low-friction publish workflow per campaign or content update
- Produce deterministic, auditable output (block templates checked into version control)
- Enforce accessibility requirements (alt text) at pipeline level, not as an afterthought
- Keep existing Divi-built pages unaffected

---

## Directory Structure

```
wp-pipeline/
├── figma_connector.py        # exists — extracts tokens, specs, assets from Figma API
├── flickr_fetcher.py         # downloads photos by Flickr photo ID
├── asset_uploader.py         # uploads assets to WP media library, returns ID/URL map
├── content_mapper.py         # parses spec.md, resolves assets, validates variables
├── wp_publisher.py           # substitutes block template, creates/updates WP page via REST API
├── pipeline.py               # main entry point — orchestrates all steps
│
├── templates/                # one .html file per page type
│   ├── hero-landing.html
│   ├── hero-landing.yaml     # sidecar manifest: required/optional variables + fallbacks
│   └── …
│
├── updates/                  # one directory per content update
│   └── YYYY-MM-DD Update Name/
│       ├── spec.md           # page configuration and content
│       ├── run-manifest.json # written by pipeline on completion (asset IDs, page ID)
│       └── *.png / *.jpg     # local assets (screenshots, custom images)
│
├── .env                      # credentials (not committed)
└── claude/specs/             # design documents
```

**Staging directory:** The pipeline creates a `staging/` directory inside the update directory (e.g. `updates/2025-04-01 Spring Campaign/staging/`) to hold all collected assets before upload. It is ephemeral — the pipeline creates it at the start of a run and deletes it on successful completion. On failure it is left in place so assets can be inspected.

---

## The `spec.md` Format

Each update directory contains a single `spec.md`. It has two parts: YAML frontmatter (page metadata) and Markdown sections (content variables).

### Frontmatter

```yaml
---
page_type: hero-landing          # references a block template in templates/
figma_file: ABC123XYZ            # Figma file key (from the URL)
figma_page: Homepage             # optional: restrict to a specific Figma page
wp_page_title: Spring Campaign 2025
wp_page_slug: spring-campaign-2025
wp_page_id: 42                   # omit to create a new page; set to update existing
wp_status: draft                 # draft (default) | publish
---
```

### Content sections

Each `## section_name` heading corresponds to a `{{variable}}` in the block template. Text beneath the heading is the value. **All text variables must be explicitly provided in `spec.md`** — the pipeline does not fall back to Figma text content in v1. (Figma text extraction is a future enhancement; see Open Questions.)

```markdown
## hero_heading
Welcome to Spring 2025

## hero_subheading
Discover what's new this season.

## hero_image
flickr:12345678

## hero_image_alt
A vibrant spring garden with colourful flowers in bloom.

## feature_image
figma:Feature Screenshot

## feature_image_alt
Screenshot of the CommCare mobile interface on an Android device.

## cta_label
Learn more

## cta_url
https://www.dimagi.com/programs/
```

### Asset source prefixes

| Prefix | Source | Canonical filename |
|--------|--------|--------------------|
| `flickr:ID` | Download photo by Flickr photo ID | `flickr-{ID}.{ext}` (extension from download URL) |
| `figma:Name` | Export named component/frame from Figma | `figma-{slugified-name}.png` |
| `./filename` | Local file in the same update directory | original filename |

The canonical filename format ensures deduplication checks against the WP media library are deterministic across re-runs.

### Accessibility

Every image variable must have a paired `_alt` variable. The pipeline will error if any image variable is present in the spec without a corresponding `_alt` value. There is no silent fallback — alt text must be explicit in `spec.md`.

---

## Block Templates

Templates live in `templates/` and are version-controlled. Each page type has:
- A `.html` file: Gutenberg block markup with `{{variable}}` placeholders
- A `.yaml` sidecar manifest: declares each variable as required or optional, with fallback values for optional ones

### Variable naming conventions

- Text variables: `section_name` (e.g. `hero_heading`, `feature_body`)
- Image variables come as four related variables: `x_image` (source ref in spec.md), `x_image_id` (set by pipeline after upload), `x_image_url` (set by pipeline after upload), `x_image_alt` (from spec.md). Only `x_image` and `x_image_alt` appear in `spec.md`; `x_image_id` and `x_image_url` are injected by the pipeline after the upload step.

### Section types mapped to Gutenberg blocks

| Section | Core block(s) |
|---------|---------------|
| Hero (full-bleed image + overlay + heading + CTA) | `wp:cover` |
| Trust / logo bar | `wp:group` + `wp:columns` |
| Feature section (image + text side by side) | `wp:columns` |
| Icon card grid (2×2 or 4-column) | `wp:columns` + `wp:group` |
| Full-width CTA banner | `wp:cover` or `wp:group` |

### Example template fragment

```html
<!-- wp:cover {"id":{{hero_image_id}},"url":"{{hero_image_url}}","dimRatio":50,"overlayColor":"vivid-purple"} -->
<div class="wp-block-cover">
  <img class="wp-block-cover__image-background"
       src="{{hero_image_url}}"
       alt="{{hero_image_alt}}" />
  <div class="wp-block-cover__inner-container">
    <!-- wp:heading {"level":1} -->
    <h1>{{hero_heading}}</h1>
    <!-- /wp:heading -->
    <!-- wp:paragraph -->
    <p>{{hero_subheading}}</p>
    <!-- /wp:paragraph -->
    <!-- wp:buttons -->
    <div class="wp-block-buttons">
      <!-- wp:button -->
      <div class="wp-block-button">
        <a class="wp-block-button__link" href="{{cta_url}}">{{cta_label}}</a>
      </div>
      <!-- /wp:button -->
    </div>
    <!-- /wp:buttons -->
  </div>
</div>
<!-- /wp:cover -->
```

---

## Pipeline Data Flow

```
1. Parse spec.md  (content_mapper.py)
   → page_type, figma_file, figma_page, wp metadata, content variables, asset references
   → validate all required variables present (exit with error if not)
   → validate all image variables have paired _alt values
   → returns: variable dict (text values + unresolved asset source refs)

2. Collect assets
   ├── figma_connector.py  — export named Figma components → staging/
   ├── flickr_fetcher.py   — download Flickr photos → staging/ (filename: flickr-{ID}.jpg)
   └── copy local files    — copy ./ assets from update dir → staging/

3. Upload assets  (asset_uploader.py)
   → for each file in staging/:
       search WP media library: GET /wp/v2/media?search={filename}
       confirm exact filename match on results (search is full-text, not exact)
       if found: reuse existing attachment ID and URL
       if not:   POST /wp/v2/media, set alt_text from variable dict
   → write run-manifest.json with {filename → {id, url}} for all assets
   → returns: asset map {filename → {id, url}}

4. Resolve and return filled variable dict  (content_mapper.py)
   → inject x_image_id and x_image_url for each image variable from asset map
   → returns: fully resolved variable dict

5. Publish page  (wp_publisher.py)
   → load templates/{page_type}.html
   → substitute all {{variables}} from resolved variable dict
   → if wp_page_id set: POST /wp/v2/pages/{id}  (update)
   → else:              POST /wp/v2/pages         (create)
   → set wp_page_slug; if slug already in use by a different page, exit with error
   → status: draft by default
   → update run-manifest.json with resulting page ID and admin preview URL
   → print admin preview URL to stdout
```

Run for a single update:
```bash
python pipeline.py ./updates/2025-04-01\ Spring\ Campaign/
```

---

## Script Responsibilities

### `figma_connector.py` (exists)
Fetches design tokens, component specs, text content, and exports named assets from the Figma REST API. Outputs to a staging directory. Called with `--file`, `--out`, and optionally `--page`. Asset filenames use the format `figma-{slugified-component-name}.png`.

### `flickr_fetcher.py`
Given a Flickr photo ID, fetches available image sizes via the Flickr API and downloads the largest. Saves to staging as `flickr-{ID}.{ext}` where `{ext}` is derived from the actual download URL (not assumed to be `.jpg` — Flickr originals may be PNG or other formats). Requires `FLICKR_API_KEY` in `.env`.

### `asset_uploader.py`
Uploads each staged asset to WordPress via `POST /wp/v2/media`. Sets `alt_text` from the variable dict. Before uploading, checks for an existing media attachment with the same canonical filename via `GET /wp/v2/media?search={filename}` — reuses it if found. Returns an asset map `{filename → {id, url}}` and records it in `run-manifest.json`.

### `content_mapper.py`
Parses `spec.md` (YAML frontmatter + Markdown sections). Validates all required template variables are present and all image variables have `_alt` pairs. Resolves asset source refs (`flickr:`, `figma:`, `./`) to canonical filenames. After the upload step, injects `x_image_id` and `x_image_url` values from the asset map. Returns a fully resolved variable dict — it does **not** perform template string substitution.

### `wp_publisher.py`
Loads the block template for the given `page_type`, performs `{{variable}}` substitution using the resolved variable dict, then creates or updates the WordPress page via the REST API. Handles `wp_page_slug` by passing it in the API payload; if the slug is already in use by a different page, exits with an error rather than silently accepting a renamed slug. Logs the WP admin preview URL on completion.

### `pipeline.py`
Orchestrates all steps in sequence for a given update directory. Accepts the directory path as its only argument. Exits with a non-zero code and clear error message on any failure. Creates `staging/` at the start and deletes it on successful completion.

---

## Run Manifest

On each run, `pipeline.py` writes (or updates) `run-manifest.json` in the update directory. This records:
- All uploaded asset filenames with their WP attachment IDs and URLs
- The resulting WP page ID and admin preview URL
- Run timestamp and status (`success` | `failed`)

This enables safe re-runs: if a run fails partway through, re-running will skip already-uploaded assets (deduplication by canonical filename) and will update the page rather than create a duplicate (if a page ID was recorded). It also gives the operator visibility into what was left in the WP media library in the event of a partial failure.

---

## Error Handling

| Scenario | Behaviour |
|----------|-----------|
| Required template variable missing | Exit before uploading anything |
| Image variable has no `_alt` | Exit before uploading anything |
| Figma component name not found | Exit with list of available component names |
| Flickr photo ID not found / API error | Exit with message |
| WP media upload fails | Exit; `run-manifest.json` records what was uploaded before failure |
| WP page create/update fails | Exit with HTTP status and WP error message |
| `wp_page_id` set but page not found in WP | Exit with message (don't silently create duplicate) |
| `wp_page_slug` already in use by a different page | Exit with message |
| Re-running same update | Safe — asset deduplication by canonical filename + page update by ID |
| Partial failure (assets uploaded, page not created) | Re-run is safe; already-uploaded assets are reused via deduplication |

---

## Credentials & Authentication

```
# .env
FIGMA_TOKEN=figd_xxx
FLICKR_API_KEY=xxx
WP_BASE_URL=https://stg-dimagi-dimagistage.kinsta.cloud
WP_USER=pipeline-user
WP_APP_PASSWORD=xxxx xxxx xxxx xxxx
```

WordPress authentication uses **Application Passwords** (native since WP 5.6, no plugin required). The pipeline WordPress user requires at minimum the **Editor** role — the Author role is insufficient for creating and updating pages in default WordPress.

---

## What Is Out of Scope

- Migrating existing Divi pages to Gutenberg (existing pages are untouched)
- A GUI or web interface for running the pipeline
- Automated publishing without human draft review (by design)
- Custom Gutenberg block development (core blocks are sufficient for current page types)
- Video assets (Figma and Flickr are image-only sources)
- Figma text node extraction as a fallback for spec.md text variables (v1 requires all text to be explicit in spec.md)

---

## Open Questions / Future Work

- **Figma text extraction:** A future enhancement could allow omitting text variables from spec.md and falling back to matched Figma text nodes. This requires defining a naming convention between Figma node names and template variable names (e.g. exact match, or a `wp:variable-name` annotation on the Figma layer).
- **Template library:** As more page types are added, a naming convention and index for templates should be established.
- **Staging vs production:** The pipeline targets a single `WP_BASE_URL`. A `--env staging|production` flag could allow targeting different environments from the same update directory.
