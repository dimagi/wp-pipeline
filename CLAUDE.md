## Commands

```bash
.venv/bin/pytest          # run all tests
.venv/bin/pytest tests/test_content_mapper.py -v  # single module
.venv/bin/python pipeline.py <update-dir>         # run pipeline
```

## Setup

```bash
uv venv && uv pip install -e ".[dev]"
cp .env.example .env  # fill in credentials
```

## Package management

Use `uv pip`, not `pip` — the virtualenv is managed by uv.

## Architecture

Five modules, each with one responsibility:
- `content_mapper.py` — parse `spec.md`, validate vars, resolve asset refs
- `flickr_fetcher.py` — download Flickr photo by ID → `flickr-{id}.{ext}`
- `asset_uploader.py` — upload to WP media library, deduplicate by canonical filename
- `wp_publisher.py` — substitute `{{vars}}` in block template, POST to WP REST API
- `pipeline.py` — orchestrate all steps; entry point

## Key directories

- `templates/` — `.html` + `.yaml` pairs per page type (version-controlled)
- `updates/` — one dir per content update, contains `spec.md` and local assets
- `tests/fixtures/` — shared test fixtures (sample spec, template manifest, template HTML)

## Gotchas

- WordPress page updates use `POST /wp/v2/pages/{id}`, not `PUT`
- WP media search is full-text (not exact) — `asset_uploader` confirms exact filename match
- `wp_page_id` in spec frontmatter may be a string from YAML; `wp_publisher` normalises to `int`
- Staging dir is deleted on success; left in place on failure for inspection
