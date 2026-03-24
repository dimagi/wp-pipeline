WordPress Pipeline
==================

A template-driven pipeline that publishes WordPress pages from Figma
assets, Flickr photos, and Markdown spec files via the WordPress REST
API. Pages are published as drafts for human review.

## Installation

Requires Python 3.13+.

```bash
uv venv
uv pip install -e ".[dev]"
```

## Configuration

Copy `.env.example` to `.env` and fill in your credentials:

```
FIGMA_TOKEN=figd_xxx
FLICKR_API_KEY=xxx
WP_BASE_URL=https://your-site.example.com
WP_USER=pipeline-user
WP_APP_PASSWORD=xxxx xxxx xxxx xxxx
```

WordPress authentication uses
[Application Passwords](https://make.wordpress.org/core/2020/11/05/application-passwords-integration-guide/)
(WP 5.6+). The pipeline user requires the **Editor** role.

## Usage

Each content update lives in its own directory under `updates/`:

```
updates/
└── 2025-04-01 Spring Campaign/
    └── spec.md        # page configuration and content
```

Run the pipeline:

```bash
python pipeline.py "updates/2025-04-01 Spring Campaign/"
```

On success it prints the WP admin preview URL and writes `run-manifest.json` to the update directory.

## The spec file

`spec.md` has YAML frontmatter followed by Markdown sections, one per
template variable:

```markdown
---
page_type: hero-landing
figma_file: ABC123XYZ
wp_page_title: Spring Campaign 2025
wp_page_slug: spring-campaign-2025
wp_status: draft
---

## hero_heading
Welcome to Spring 2025

## hero_image
flickr:12345678

## hero_image_alt
A vibrant spring garden with colourful flowers in bloom.
```

**Asset sources:**

| Prefix                 | Source                                  |
|------------------------|-----------------------------------------|
| `flickr:ID`            | Download photo from Flickr by photo ID  |
| `figma:Component Name` | Export named component/frame from Figma |
| `./filename.jpg`       | Local file in the update directory      |

Every image variable must have a paired `_alt` variable.

## Templates

Templates live in `templates/`, one `.html` + `.yaml` pair per page
type. See `templates/hero-landing.*` for an example. Add new page types
by adding a new pair.

## Running tests

```bash
pytest
```
