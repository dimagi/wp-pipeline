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
├── wp_publisher.py           # fills block template, creates/updates WP page via REST API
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
│       └── *.png / *.jpg     # local assets (screenshots, custom images)
│
├── .env                      # credentials (not committed)
└── claude/specs/             # design documents
```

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

Each `## section_name` heading corresponds to a `{{variable}}` in the block template. Text beneath the heading is the value. Omitting a section falls back to whatever text appears in the Figma design for that slot.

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

| Prefix | Source |
|--------|--------|
| `flickr:ID` | Download photo by Flickr photo ID |
| `figma:Name` | Export named component/frame from Figma |
| `./filename` | Local file in the same update directory |

### Accessibility

Every image variable must have a paired `_alt` variable. The pipeline will:
- Error if a required image has no alt text in the spec and no fallback in the Figma component description
- Warn (configurable to error) if alt text appears auto-populated and hasn't been reviewed

---

## Block Templates

Templates live in `templates/` and are version-controlled. Each page type has:
- A `.html` file: Gutenberg block markup with `{{variable}}` placeholders
- A `.yaml` sidecar manifest: declares each variable as required or optional, with fallback values for optional ones

### Variable naming conventions

- Text variables: `section_name` (e.g. `hero_heading`, `feature_body`)
- Image variables come in triples: `x_image` (source ref in spec), `x_image_id` (set by pipeline after upload), `x_image_url` (set by pipeline after upload), `x_image_alt` (from spec)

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
1. Parse spec.md
   → page_type, figma_file, figma_page, wp metadata, content variables, asset references

2. Collect assets
   ├── figma_connector.py  — export named Figma components to staging/
   ├── flickr_fetcher.py   — download Flickr photos to staging/
   └── copy local files    — copy ./ assets from update dir to staging/

3. Upload assets  (asset_uploader.py)
   → POST /wp/v2/media for each file
   → set alt_text at upload time
   → check for existing media by filename before uploading (deduplication)
   → returns: { filename → { id, url } }

4. Fill template  (content_mapper.py)
   → load templates/{page_type}.html
   → validate all required variables are present (exit with error if not)
   → substitute {{variables}} with content + asset IDs/URLs

5. Publish page  (wp_publisher.py)
   → if wp_page_id set: PUT /wp/v2/pages/{id}
   → else:              POST /wp/v2/pages
   → status: draft by default
   → returns: WP page URL
```

Run for a single update:
```bash
python pipeline.py ./updates/2025-04-01\ Spring\ Campaign/
```

---

## Script Responsibilities

### `figma_connector.py` (exists)
Fetches design tokens, component specs, text content, and exports named assets from the Figma REST API. Outputs to a staging directory. Called with `--file`, `--out`, and optionally `--page`.

### `flickr_fetcher.py`
Given a Flickr photo ID, fetches available image sizes via the Flickr API and downloads the largest. Requires `FLICKR_API_KEY` in `.env`.

### `asset_uploader.py`
Uploads each staged asset to WordPress via `POST /wp/v2/media`. Sets `alt_text` from the variable map. Checks for existing media by filename before uploading to avoid duplicates. Returns a `filename → {id, url}` map.

### `content_mapper.py`
Parses `spec.md` (YAML frontmatter + Markdown sections). Resolves asset references (`flickr:`, `figma:`, `./`) against the uploader's map. Loads the template manifest and validates all required variables are present. Returns a filled variable dict ready for template substitution.

### `wp_publisher.py`
Loads the block template, substitutes all `{{variables}}`, then creates or updates the WordPress page via the REST API. Logs the resulting draft URL.

### `pipeline.py`
Orchestrates all steps in sequence for a given update directory. Accepts the directory path as its only argument. Exits with a non-zero code and clear error message on any failure before writing to WordPress.

---

## Error Handling

| Scenario | Behaviour |
|----------|-----------|
| Required template variable missing | Exit before uploading anything |
| Image variable has no alt text | Error by default (configurable to warn) |
| Figma component name not found | Exit with list of available component names |
| Flickr photo ID not found / API error | Exit with message |
| WP media upload fails | Exit; no page is created |
| WP page create/update fails | Exit with HTTP status and WP error message |
| `wp_page_id` set but page not found in WP | Exit with message (don't silently create duplicate) |
| Re-running same update | Safe — asset deduplication + page update by ID |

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

WordPress authentication uses **Application Passwords** (native since WP 5.6, no plugin required). The pipeline WordPress user requires at minimum the **Author** role (can create pages and upload media).

---

## What Is Out of Scope

- Migrating existing Divi pages to Gutenberg (existing pages are untouched)
- A GUI or web interface for running the pipeline
- Automated publishing without human draft review (by design)
- Custom Gutenberg block development (core blocks are sufficient for current page types)
- Video assets (Figma and Flickr are image-only sources)

---

## Open Questions / Future Work

- **Template library:** As more page types are added, a naming convention and index for templates should be established.
- **Figma text extraction:** When spec.md omits a text variable, the pipeline falls back to Figma's text nodes. The extraction logic (already partially in `figma_connector.py`) needs to map Figma text node names to template variable names — this convention needs to be defined.
- **Staging vs production:** The pipeline targets a single `WP_BASE_URL`. A `--env staging|production` flag could allow targeting different environments from the same update directory.
- **Draft review URL:** The pipeline should print the WP admin preview URL on completion so the reviewer can go directly to the draft.
