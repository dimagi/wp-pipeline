# WordPress Content Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a repeating, template-driven pipeline that collects assets from Figma and Flickr, validates a Markdown spec, and publishes Gutenberg-block WordPress pages via the REST API.

**Architecture:** Five new scripts (`flickr_fetcher`, `content_mapper`, `asset_uploader`, `wp_publisher`, `pipeline`) plus minor updates to the existing `figma_connector`. Each script has one clear responsibility and communicates through well-defined return values. The pipeline is two-pass: assets are collected and uploaded before any page is written to WordPress.

**Tech Stack:** Python 3.13, `requests`, `pyyaml`, `python-dotenv`, `pytest`, `pytest-mock`, `responses`

---

## File Map

| File | Status | Responsibility |
|------|--------|----------------|
| `figma_connector.py` | modify | Update asset output filenames to `figma-{slug}.png` canonical format |
| `content_mapper.py` | create | Parse spec.md, validate variables, resolve asset refs → canonical filenames; phase-2 injects IDs/URLs |
| `flickr_fetcher.py` | create | Download Flickr photo by ID to staging dir as `flickr-{ID}.{ext}` |
| `asset_uploader.py` | create | Upload staged files to WP media library; deduplication; update run-manifest.json |
| `wp_publisher.py` | create | Substitute `{{variables}}` in block template; create/update WP page via REST API |
| `pipeline.py` | create | Orchestrate all steps; manage `staging/` lifecycle; write run-manifest.json |
| `templates/hero-landing.html` | create | Example Gutenberg block template for hero-style landing page |
| `templates/hero-landing.yaml` | create | Sidecar manifest: variable names, types (image/text), required/optional |
| `updates/example/spec.md` | create | Example spec using the hero-landing template |
| `pyproject.toml` | create | Project metadata and dependencies |
| `tests/conftest.py` | create | Shared fixtures: paths, sample parsed spec, WP config dict |
| `tests/test_content_mapper.py` | create | Unit tests for parsing, validation, asset ref resolution, ID injection |
| `tests/test_flickr_fetcher.py` | create | Unit tests for Flickr API call and file download (HTTP mocked) |
| `tests/test_asset_uploader.py` | create | Unit tests for upload, deduplication, manifest writing (HTTP mocked) |
| `tests/test_wp_publisher.py` | create | Unit tests for template substitution and WP API calls (HTTP mocked) |
| `tests/test_pipeline.py` | create | Integration tests for the full orchestration (all HTTP mocked) |

---

## Task 1: Project scaffolding

**Files:**
- Create: `pyproject.toml`
- Create: `tests/conftest.py`
- Create: `tests/fixtures/hero-landing.yaml`
- Create: `tests/fixtures/sample-spec.md`

- [ ] **Step 1: Create `pyproject.toml`**

```toml
[project]
name = "wp-pipeline"
version = "0.1.0"
requires-python = ">=3.13"
dependencies = [
    "requests>=2.32",
    "python-dotenv>=1.0",
    "pyyaml>=6.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=9.0",
    "pytest-mock>=3.14",
    "responses>=0.25",
]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

- [ ] **Step 2: Install dev dependencies**

```bash
uv pip install pytest-mock responses
```

Expected: both packages install without error.

- [ ] **Step 3: Create fixture files**

Create `tests/fixtures/hero-landing.yaml`:

```yaml
variables:
  - name: hero_heading
    type: text
    required: true
  - name: hero_subheading
    type: text
    required: true
  - name: hero_image
    type: image
    required: true
  - name: hero_image_alt
    type: text
    required: true
  - name: cta_label
    type: text
    required: true
  - name: cta_url
    type: text
    required: true
  - name: feature_heading
    type: text
    required: false
    fallback: ""
  - name: feature_body
    type: text
    required: false
    fallback: ""
  - name: feature_image
    type: image
    required: false
  - name: feature_image_alt
    type: text
    required: false
    fallback: ""
```

Create `tests/fixtures/sample-spec.md`:

```markdown
---
page_type: hero-landing
figma_file: ABC123XYZ
figma_page: Homepage
wp_page_title: Spring Campaign 2025
wp_page_slug: spring-campaign-2025
wp_status: draft
---

## hero_heading
Welcome to Spring 2025

## hero_subheading
Discover what's new this season.

## hero_image
flickr:12345678

## hero_image_alt
A vibrant spring garden with colourful flowers in bloom.

## cta_label
Learn more

## cta_url
https://www.dimagi.com/programs/
```

- [ ] **Step 4: Create `tests/conftest.py`**

```python
import pytest
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"

@pytest.fixture
def fixtures_dir():
    return FIXTURES

@pytest.fixture
def sample_spec_path(tmp_path, fixtures_dir):
    """Copy sample spec to a tmp update dir so local asset refs resolve."""
    spec = (fixtures_dir / "sample-spec.md").read_text()
    (tmp_path / "spec.md").write_text(spec)
    return tmp_path / "spec.md"

@pytest.fixture
def template_dir(tmp_path, fixtures_dir):
    """Copy fixture templates to a tmp templates dir."""
    import shutil
    tdir = tmp_path / "templates"
    tdir.mkdir()
    shutil.copy(fixtures_dir / "hero-landing.yaml", tdir / "hero-landing.yaml")
    return tdir

@pytest.fixture
def wp_config():
    return {
        "base_url": "https://example.com",
        "user": "pipeline-user",
        "app_password": "xxxx xxxx xxxx xxxx",
    }
```

- [ ] **Step 5: Verify pytest discovers tests**

```bash
pytest tests/ --collect-only
```

Expected: "no tests ran" (no test files yet — that's fine).

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml tests/
git commit -m "feat: add project scaffolding, fixtures, and conftest"
```

---

## Task 2: `content_mapper.py`

**Files:**
- Create: `content_mapper.py`
- Create: `tests/test_content_mapper.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_content_mapper.py`:

```python
import pytest
from pathlib import Path
from content_mapper import parse_spec, resolve_assets, SpecError


def test_parse_returns_frontmatter_and_variables(sample_spec_path, template_dir):
    result = parse_spec(sample_spec_path, template_dir)
    assert result["frontmatter"]["page_type"] == "hero-landing"
    assert result["frontmatter"]["wp_page_slug"] == "spring-campaign-2025"
    assert result["variables"]["hero_heading"] == "Welcome to Spring 2025"
    assert result["variables"]["cta_url"] == "https://www.dimagi.com/programs/"


def test_parse_resolves_flickr_ref_to_canonical(sample_spec_path, template_dir):
    result = parse_spec(sample_spec_path, template_dir)
    # hero_image is "flickr:12345678" → canonical prefix "flickr-12345678"
    assert result["asset_refs"]["hero_image"]["source"] == "flickr:12345678"
    assert result["asset_refs"]["hero_image"]["canonical_prefix"] == "flickr-12345678"


def test_parse_resolves_figma_ref_to_canonical(tmp_path, template_dir):
    spec_text = """---
page_type: hero-landing
wp_page_title: Test
wp_page_slug: test
wp_status: draft
---

## hero_heading
Hello

## hero_subheading
World

## hero_image
figma:Hero Banner

## hero_image_alt
A hero banner image.

## cta_label
Click

## cta_url
https://example.com
"""
    spec_path = tmp_path / "spec.md"
    spec_path.write_text(spec_text)
    result = parse_spec(spec_path, template_dir)
    assert result["asset_refs"]["hero_image"]["canonical_prefix"] == "figma-hero-banner"


def test_parse_resolves_local_ref(tmp_path, template_dir):
    spec_text = """---
page_type: hero-landing
wp_page_title: Test
wp_page_slug: test
wp_status: draft
---

## hero_heading
Hello

## hero_subheading
World

## hero_image
./custom-image.png

## hero_image_alt
A custom image.

## cta_label
Click

## cta_url
https://example.com
"""
    spec_path = tmp_path / "spec.md"
    spec_path.write_text(spec_text)
    result = parse_spec(spec_path, template_dir)
    assert result["asset_refs"]["hero_image"]["canonical_prefix"] == "custom-image.png"


def test_parse_raises_on_missing_required_variable(tmp_path, template_dir):
    spec_text = """---
page_type: hero-landing
wp_page_title: Test
wp_page_slug: test
wp_status: draft
---

## hero_heading
Hello
"""
    (tmp_path / "spec.md").write_text(spec_text)
    with pytest.raises(SpecError, match="Missing required variables"):
        parse_spec(tmp_path / "spec.md", template_dir)


def test_parse_raises_on_image_missing_alt(tmp_path, template_dir):
    spec_text = """---
page_type: hero-landing
wp_page_title: Test
wp_page_slug: test
wp_status: draft
---

## hero_heading
Hello

## hero_subheading
World

## hero_image
flickr:99999

## cta_label
Click

## cta_url
https://example.com
"""
    (tmp_path / "spec.md").write_text(spec_text)
    with pytest.raises(SpecError, match="hero_image_alt"):
        parse_spec(tmp_path / "spec.md", template_dir)


def test_parse_raises_on_missing_page_type(tmp_path, template_dir):
    (tmp_path / "spec.md").write_text("---\nwp_page_title: Test\n---\n")
    with pytest.raises(SpecError, match="page_type"):
        parse_spec(tmp_path / "spec.md", template_dir)


def test_resolve_assets_injects_id_and_url(sample_spec_path, template_dir):
    parsed = parse_spec(sample_spec_path, template_dir)
    asset_map = {"flickr-12345678.jpg": {"id": 99, "url": "https://example.com/flickr-12345678.jpg"}}
    variables = resolve_assets(parsed, asset_map)
    assert variables["hero_image_id"] == "99"
    assert variables["hero_image_url"] == "https://example.com/flickr-12345678.jpg"


def test_resolve_assets_raises_if_asset_missing(sample_spec_path, template_dir):
    parsed = parse_spec(sample_spec_path, template_dir)
    with pytest.raises(SpecError, match="hero_image"):
        resolve_assets(parsed, {})
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
pytest tests/test_content_mapper.py -v
```

Expected: `ImportError: No module named 'content_mapper'`

- [ ] **Step 3: Implement `content_mapper.py`**

```python
"""
content_mapper.py
Parses a spec.md file and returns a variable dict for template substitution.

Two-phase usage:
  parsed = parse_spec(spec_path, template_dir)
  variables = resolve_assets(parsed, asset_map)
"""

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


class SpecError(ValueError):
    """Raised when spec.md is invalid or missing required content."""


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def _parse_markdown_sections(body: str) -> dict[str, str]:
    """Parse ## heading / value pairs from a markdown body string."""
    sections: dict[str, str] = {}
    current_key: str | None = None
    lines: list[str] = []
    for line in body.splitlines():
        if line.startswith("## "):
            if current_key is not None:
                sections[current_key] = "\n".join(lines).strip()
            current_key = line[3:].strip()
            lines = []
        else:
            lines.append(line)
    if current_key is not None:
        sections[current_key] = "\n".join(lines).strip()
    return sections


def _load_manifest(template_dir: Path, page_type: str) -> list[dict]:
    manifest_path = template_dir / f"{page_type}.yaml"
    if not manifest_path.exists():
        raise SpecError(f"Template manifest not found: {manifest_path}")
    data = yaml.safe_load(manifest_path.read_text())
    return data.get("variables", [])


def _canonical_prefix(source_ref: str) -> str:
    """Return canonical filename prefix (no extension) for an asset source ref."""
    if source_ref.startswith("flickr:"):
        return f"flickr-{source_ref[7:].strip()}"
    if source_ref.startswith("figma:"):
        return f"figma-{_slugify(source_ref[6:].strip())}"
    if source_ref.startswith("./"):
        return source_ref[2:]
    raise SpecError(f"Unknown asset source prefix: {source_ref!r}")


def _is_asset_ref(value: str) -> bool:
    return value.startswith(("flickr:", "figma:", "./"))


def parse_spec(spec_path: Path, template_dir: Path) -> dict[str, Any]:
    """
    Phase 1: Parse spec.md, validate required variables, resolve asset refs.

    Returns a dict with keys:
      frontmatter  — dict from YAML frontmatter
      variables    — {name: value} for all text variables
      image_vars   — list of image-type variable names (from manifest)
      asset_refs   — {var_name: {source, canonical_prefix}} for image variables
    """
    text = spec_path.read_text()
    if not text.startswith("---"):
        raise SpecError("spec.md must begin with YAML frontmatter (---)")
    parts = text.split("---", 2)
    if len(parts) < 3:
        raise SpecError("spec.md frontmatter is not closed with ---")

    frontmatter: dict = yaml.safe_load(parts[1]) or {}
    if not frontmatter.get("page_type"):
        raise SpecError("spec.md frontmatter must include 'page_type'")

    sections = _parse_markdown_sections(parts[2])
    page_type: str = frontmatter["page_type"]
    manifest = _load_manifest(template_dir, page_type)

    # Validate required variables
    missing = [
        v["name"]
        for v in manifest
        if v.get("required", True)
        and v["name"] not in sections
        and v["name"] not in frontmatter
    ]
    if missing:
        raise SpecError(f"Missing required variables: {', '.join(missing)}")

    # Identify image-type variables from manifest
    image_var_names = {v["name"] for v in manifest if v.get("type") == "image"}

    # Validate image _alt pairs
    for img_var in image_var_names:
        if img_var in sections:
            alt_key = f"{img_var}_alt"
            if alt_key not in sections:
                raise SpecError(
                    f"Image variable '{img_var}' requires a paired '{alt_key}' in spec.md"
                )

    # Build asset_refs for image variables that have a source ref
    asset_refs: dict[str, dict] = {}
    for img_var in image_var_names:
        if img_var in sections and _is_asset_ref(sections[img_var]):
            source = sections[img_var]
            asset_refs[img_var] = {
                "source": source,
                "canonical_prefix": _canonical_prefix(source),
            }

    return {
        "frontmatter": frontmatter,
        "variables": sections,
        "image_vars": list(image_var_names),
        "asset_refs": asset_refs,
    }


def resolve_assets(parsed: dict[str, Any], asset_map: dict[str, dict]) -> dict[str, str]:
    """
    Phase 2: Inject x_image_id and x_image_url from the asset_map.

    asset_map: {canonical_filename (with extension) → {id, url}}
    Returns a fully resolved variable dict ready for template substitution.
    """
    variables = dict(parsed["variables"])
    asset_refs = parsed["asset_refs"]

    for var_name, ref_info in asset_refs.items():
        prefix = ref_info["canonical_prefix"]
        # Match by exact key or by prefix (for flickr, extension unknown at parse time)
        matched = asset_map.get(prefix) or next(
            (v for k, v in asset_map.items() if k == prefix or k.startswith(prefix + ".")),
            None,
        )
        if not matched:
            raise SpecError(
                f"Asset not found in upload map for variable '{var_name}' "
                f"(looking for '{prefix}' in {list(asset_map.keys())})"
            )
        variables[f"{var_name}_id"] = str(matched["id"])
        variables[f"{var_name}_url"] = matched["url"]

    return variables
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_content_mapper.py -v
```

Expected: all 9 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add content_mapper.py tests/test_content_mapper.py tests/fixtures/
git commit -m "feat: add content_mapper with spec parsing and variable validation"
```

---

## Task 3: `flickr_fetcher.py`

**Files:**
- Create: `flickr_fetcher.py`
- Create: `tests/test_flickr_fetcher.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_flickr_fetcher.py`:

```python
import pytest
import responses as rsps_lib
from pathlib import Path
from flickr_fetcher import fetch_photo, FlickrError


FLICKR_API = "https://www.flickr.com/services/rest/"


@rsps_lib.activate
def test_fetch_downloads_largest_jpeg(tmp_path):
    # Mock sizes API
    rsps_lib.add(
        rsps_lib.GET,
        FLICKR_API,
        json={
            "sizes": {
                "size": [
                    {"label": "Small", "source": "https://farm1.static.flickr.com/small.jpg", "width": "320"},
                    {"label": "Original", "source": "https://farm1.static.flickr.com/original.jpg", "width": "4000"},
                    {"label": "Large", "source": "https://farm1.static.flickr.com/large.jpg", "width": "1024"},
                ]
            }
        },
    )
    # Mock image download
    rsps_lib.add(rsps_lib.GET, "https://farm1.static.flickr.com/original.jpg", body=b"IMGDATA")

    result = fetch_photo("12345678", tmp_path, api_key="test-key")

    assert result.name == "flickr-12345678.jpg"
    assert result.read_bytes() == b"IMGDATA"


@rsps_lib.activate
def test_fetch_uses_extension_from_url(tmp_path):
    rsps_lib.add(
        rsps_lib.GET,
        FLICKR_API,
        json={
            "sizes": {
                "size": [
                    {"label": "Original", "source": "https://farm1.static.flickr.com/original.png", "width": "4000"},
                ]
            }
        },
    )
    rsps_lib.add(rsps_lib.GET, "https://farm1.static.flickr.com/original.png", body=b"PNGDATA")

    result = fetch_photo("99999", tmp_path, api_key="test-key")
    assert result.suffix == ".png"
    assert result.name == "flickr-99999.png"


@rsps_lib.activate
def test_fetch_raises_on_api_error(tmp_path):
    rsps_lib.add(rsps_lib.GET, FLICKR_API, status=500)
    with pytest.raises(FlickrError, match="Flickr API error"):
        fetch_photo("badid", tmp_path, api_key="test-key")


@rsps_lib.activate
def test_fetch_raises_on_no_sizes(tmp_path):
    rsps_lib.add(rsps_lib.GET, FLICKR_API, json={"sizes": {"size": []}})
    with pytest.raises(FlickrError, match="No sizes"):
        fetch_photo("empty", tmp_path, api_key="test-key")
```

- [ ] **Step 2: Run to verify failure**

```bash
pytest tests/test_flickr_fetcher.py -v
```

Expected: `ImportError: No module named 'flickr_fetcher'`

- [ ] **Step 3: Implement `flickr_fetcher.py`**

```python
"""
flickr_fetcher.py
Downloads a Flickr photo by ID to a destination directory.

Output filename: flickr-{photo_id}.{ext}
where ext is derived from the actual download URL.
"""

from pathlib import Path
from urllib.parse import urlparse
import requests


FLICKR_API = "https://www.flickr.com/services/rest/"


class FlickrError(RuntimeError):
    """Raised when the Flickr API returns an error or no usable sizes."""


def _largest_size(sizes: list[dict]) -> dict:
    """Return the size entry with the greatest integer width."""
    if not sizes:
        raise FlickrError("No sizes returned for this photo.")
    return max(sizes, key=lambda s: int(s.get("width", 0)))


def fetch_photo(photo_id: str, dest_dir: Path, api_key: str) -> Path:
    """
    Download the largest available size of a Flickr photo.

    Returns the local Path of the downloaded file.
    Filename: flickr-{photo_id}.{ext}
    """
    resp = requests.get(
        FLICKR_API,
        params={
            "method": "flickr.photos.getSizes",
            "api_key": api_key,
            "photo_id": photo_id,
            "format": "json",
            "nojsoncallback": 1,
        },
        timeout=30,
    )
    if not resp.ok:
        raise FlickrError(f"Flickr API error {resp.status_code} for photo {photo_id!r}")

    data = resp.json()
    sizes = data.get("sizes", {}).get("size", [])
    if not sizes:
        raise FlickrError(f"No sizes available for Flickr photo {photo_id!r}")

    best = _largest_size(sizes)
    url = best["source"]
    ext = Path(urlparse(url).path).suffix or ".jpg"
    dest = dest_dir / f"flickr-{photo_id}{ext}"

    img_resp = requests.get(url, timeout=60, stream=True)
    img_resp.raise_for_status()
    dest.write_bytes(img_resp.content)
    return dest
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_flickr_fetcher.py -v
```

Expected: all 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add flickr_fetcher.py tests/test_flickr_fetcher.py
git commit -m "feat: add flickr_fetcher to download photos by ID"
```

---

## Task 4: Update `figma_connector.py`

The existing `figma_connector.py` exports assets with arbitrary filenames (`safe_filename(node_name).fmt`). Update it to produce `figma-{slug}.png` canonical filenames so the pipeline's deduplication logic works.

**Files:**
- Modify: `figma_connector.py` — update `safe_filename` → `figma_filename`, update download loop

- [ ] **Step 1: Read current safe_filename and download usage**

The current code at line 301:
```python
def safe_filename(name: str) -> str:
    return re.sub(r"[^a-z0-9_-]", "_", name.lower())
```

And line 409:
```python
filename = f"{safe_filename(node['name'])}.{fmt}"
```

- [ ] **Step 2: Update the filename function and its call site**

Replace `safe_filename` with a new `figma_filename` function that produces `figma-{slug}.{fmt}`:

In `figma_connector.py`, replace:
```python
def safe_filename(name: str) -> str:
    return re.sub(r"[^a-z0-9_-]", "_", name.lower())
```
with:
```python
def figma_filename(name: str, fmt: str) -> str:
    """Return canonical filename: figma-{slug}.{fmt}"""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return f"figma-{slug}.{fmt}"
```

Replace the call at line 409:
```python
filename = f"{safe_filename(node['name'])}.{fmt}"
```
with:
```python
filename = figma_filename(node["name"], fmt)
```

- [ ] **Step 3: Verify the connector still runs (smoke test)**

```bash
python figma_connector.py --help
```

Expected: prints usage without error.

- [ ] **Step 4: Commit**

```bash
git add figma_connector.py
git commit -m "feat: update figma_connector to use canonical figma-{slug}.{fmt} filenames"
```

---

## Task 5: `asset_uploader.py`

**Files:**
- Create: `asset_uploader.py`
- Create: `tests/test_asset_uploader.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_asset_uploader.py`:

```python
import json
import pytest
import responses as rsps_lib
from pathlib import Path
from asset_uploader import upload_assets, UploaderError

WP_BASE = "https://example.com"
MEDIA_URL = f"{WP_BASE}/wp/v2/media"
WP_CONFIG = {"base_url": WP_BASE, "user": "u", "app_password": "p"}


def _make_image(tmp_path: Path, name: str = "test.jpg") -> Path:
    p = tmp_path / name
    p.write_bytes(b"FAKEIMG")
    return p


@rsps_lib.activate
def test_uploads_new_file(tmp_path):
    img = _make_image(tmp_path, "flickr-111.jpg")
    # No existing media
    rsps_lib.add(rsps_lib.GET, MEDIA_URL, json=[])
    # Upload succeeds
    rsps_lib.add(rsps_lib.POST, MEDIA_URL, json={"id": 42, "source_url": "https://example.com/wp-content/uploads/flickr-111.jpg"})

    result = upload_assets(tmp_path, {"flickr-111.jpg": "A test image"}, WP_CONFIG)

    assert result["flickr-111.jpg"]["id"] == 42
    assert "flickr-111.jpg" in result["flickr-111.jpg"]["url"]


@rsps_lib.activate
def test_deduplicates_existing_file(tmp_path):
    img = _make_image(tmp_path, "flickr-222.jpg")
    # Existing media found with exact filename match
    rsps_lib.add(rsps_lib.GET, MEDIA_URL, json=[{
        "id": 77,
        "source_url": "https://example.com/wp-content/uploads/flickr-222.jpg",
        "slug": "flickr-222",
        "title": {"rendered": "flickr-222.jpg"},
    }])

    result = upload_assets(tmp_path, {"flickr-222.jpg": "Existing image"}, WP_CONFIG)

    assert result["flickr-222.jpg"]["id"] == 77
    # POST should NOT have been called
    assert len([r for r in rsps_lib.calls if r.request.method == "POST"]) == 0


@rsps_lib.activate
def test_writes_run_manifest(tmp_path):
    staging = tmp_path / "staging"
    staging.mkdir()
    img = _make_image(staging, "figma-hero.png")
    rsps_lib.add(rsps_lib.GET, MEDIA_URL, json=[])
    rsps_lib.add(rsps_lib.POST, MEDIA_URL, json={"id": 10, "source_url": "https://example.com/figma-hero.png"})

    upload_assets(staging, {"figma-hero.png": "Hero image"}, WP_CONFIG, update_dir=tmp_path)

    # Manifest is written to update_dir (tmp_path), NOT to staging/
    manifest = json.loads((tmp_path / "run-manifest.json").read_text())
    assert manifest["assets"]["figma-hero.png"]["id"] == 10


@rsps_lib.activate
def test_raises_on_upload_failure(tmp_path):
    img = _make_image(tmp_path, "bad.jpg")
    rsps_lib.add(rsps_lib.GET, MEDIA_URL, json=[])
    rsps_lib.add(rsps_lib.POST, MEDIA_URL, status=500)

    with pytest.raises(UploaderError, match="Failed to upload"):
        upload_assets(tmp_path, {"bad.jpg": "Bad image"}, WP_CONFIG)
```

- [ ] **Step 2: Run to verify failure**

```bash
pytest tests/test_asset_uploader.py -v
```

Expected: `ImportError: No module named 'asset_uploader'`

- [ ] **Step 3: Implement `asset_uploader.py`**

```python
"""
asset_uploader.py
Uploads staged assets to the WordPress media library via the REST API.
Deduplicates by canonical filename before uploading.
Updates run-manifest.json in the update directory.
"""

import json
import mimetypes
from datetime import datetime, timezone
from pathlib import Path

import requests
from requests.auth import HTTPBasicAuth


class UploaderError(RuntimeError):
    """Raised when a WP media upload fails."""


def _wp_auth(wp_config: dict) -> HTTPBasicAuth:
    return HTTPBasicAuth(wp_config["user"], wp_config["app_password"])


def _media_url(wp_config: dict) -> str:
    return f"{wp_config['base_url'].rstrip('/')}/wp/v2/media"


def _find_existing(filename: str, wp_config: dict) -> dict | None:
    """Search WP media library for an exact filename match."""
    resp = requests.get(
        _media_url(wp_config),
        params={"search": filename, "per_page": 20},
        auth=_wp_auth(wp_config),
        timeout=30,
    )
    resp.raise_for_status()
    for item in resp.json():
        # Confirm exact match — WP search is full-text, not exact
        src: str = item.get("source_url", "")
        if src.endswith(f"/{filename}") or src.endswith(filename):
            return {"id": item["id"], "url": src}
    return None


def _upload_file(filepath: Path, alt_text: str, wp_config: dict) -> dict:
    """Upload a single file and return {id, url}."""
    mime = mimetypes.guess_type(filepath.name)[0] or "application/octet-stream"
    with filepath.open("rb") as fh:
        resp = requests.post(
            _media_url(wp_config),
            headers={
                "Content-Disposition": f'attachment; filename="{filepath.name}"',
                "Content-Type": mime,
            },
            data=fh,
            auth=_wp_auth(wp_config),
            timeout=120,
        )
    if not resp.ok:
        raise UploaderError(
            f"Failed to upload '{filepath.name}': HTTP {resp.status_code} — {resp.text[:200]}"
        )
    data = resp.json()
    attachment_id = data["id"]
    # Set alt text via PATCH
    requests.post(
        f"{_media_url(wp_config)}/{attachment_id}",
        json={"alt_text": alt_text},
        auth=_wp_auth(wp_config),
        timeout=30,
    )
    return {"id": attachment_id, "url": data["source_url"]}


def _load_manifest(update_dir: Path) -> dict:
    manifest_path = update_dir / "run-manifest.json"
    if manifest_path.exists():
        return json.loads(manifest_path.read_text())
    return {"assets": {}, "page": None, "runs": []}


def _save_manifest(update_dir: Path, manifest: dict) -> None:
    (update_dir / "run-manifest.json").write_text(
        json.dumps(manifest, indent=2)
    )


def upload_assets(
    staging_dir: Path,
    alt_text_map: dict[str, str],
    wp_config: dict,
    update_dir: Path | None = None,
) -> dict[str, dict]:
    """
    Upload all files in staging_dir to WP media library.

    alt_text_map: {filename → alt text string}
    update_dir: where to read/write run-manifest.json (defaults to staging_dir's parent)
    Returns: {filename → {id, url}}
    """
    if update_dir is None:
        update_dir = staging_dir.parent
    manifest = _load_manifest(update_dir)
    asset_map: dict[str, dict] = dict(manifest.get("assets", {}))

    for filepath in sorted(staging_dir.iterdir()):
        if not filepath.is_file() or filepath.name == "run-manifest.json":
            continue
        filename = filepath.name
        # Skip if already in manifest from a previous run
        if filename in asset_map:
            continue
        # Check WP media library for duplicate
        existing = _find_existing(filename, wp_config)
        if existing:
            asset_map[filename] = existing
        else:
            alt = alt_text_map.get(filename, "")
            asset_map[filename] = _upload_file(filepath, alt, wp_config)

    manifest["assets"] = asset_map
    _save_manifest(update_dir, manifest)
    return asset_map
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_asset_uploader.py -v
```

Expected: all 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add asset_uploader.py tests/test_asset_uploader.py
git commit -m "feat: add asset_uploader with WP media upload and deduplication"
```

---

## Task 6: `wp_publisher.py`

**Files:**
- Create: `wp_publisher.py`
- Create: `tests/test_wp_publisher.py`
- Create: `tests/fixtures/hero-landing.html`

- [ ] **Step 1: Create fixture template**

Create `tests/fixtures/hero-landing.html`:

```html
<!-- wp:cover {"id":{{hero_image_id}},"url":"{{hero_image_url}}","dimRatio":50} -->
<div class="wp-block-cover">
  <img class="wp-block-cover__image-background" src="{{hero_image_url}}" alt="{{hero_image_alt}}" />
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

- [ ] **Step 2: Write failing tests**

Create `tests/test_wp_publisher.py`:

```python
import pytest
import responses as rsps_lib
from pathlib import Path
from wp_publisher import publish_page, PublisherError

WP_BASE = "https://example.com"
WP_CONFIG = {"base_url": WP_BASE, "user": "u", "app_password": "p"}
PAGES_URL = f"{WP_BASE}/wp/v2/pages"


@pytest.fixture
def template_path(fixtures_dir):
    return fixtures_dir / "hero-landing.html"


@pytest.fixture
def variables():
    return {
        "hero_heading": "Spring 2025",
        "hero_subheading": "Discover what's new.",
        "hero_image": "flickr:12345678",
        "hero_image_id": "42",
        "hero_image_url": "https://example.com/flickr-12345678.jpg",
        "hero_image_alt": "A spring garden.",
        "cta_label": "Learn more",
        "cta_url": "https://example.com/programs/",
    }


@pytest.fixture
def wp_meta():
    return {
        "wp_page_title": "Spring 2025",
        "wp_page_slug": "spring-2025",
        "wp_status": "draft",
    }


@rsps_lib.activate
def test_creates_new_page(template_path, variables, wp_meta):
    rsps_lib.add(rsps_lib.GET, PAGES_URL, json=[])  # no existing page with slug
    rsps_lib.add(rsps_lib.POST, PAGES_URL, json={"id": 55, "link": "https://example.com/?p=55"})

    result = publish_page(template_path, variables, wp_meta, WP_CONFIG)

    assert result["id"] == 55
    posted = rsps_lib.calls[-1].request
    import json
    body = json.loads(posted.body)
    assert "Spring 2025" in body["content"]
    assert body["status"] == "draft"
    assert body["slug"] == "spring-2025"


@rsps_lib.activate
def test_updates_existing_page_by_id(template_path, variables, wp_meta):
    wp_meta_with_id = {**wp_meta, "wp_page_id": 99}
    rsps_lib.add(rsps_lib.GET, f"{PAGES_URL}/99", json={"id": 99, "link": "https://example.com/?p=99"})
    rsps_lib.add(rsps_lib.POST, f"{PAGES_URL}/99", json={"id": 99, "link": "https://example.com/?p=99"})

    result = publish_page(template_path, variables, wp_meta_with_id, WP_CONFIG)
    assert result["id"] == 99


@rsps_lib.activate
def test_raises_if_page_id_not_found(template_path, variables, wp_meta):
    wp_meta_with_id = {**wp_meta, "wp_page_id": 404}
    rsps_lib.add(rsps_lib.GET, f"{PAGES_URL}/404", status=404)

    with pytest.raises(PublisherError, match="Page ID 404 not found"):
        publish_page(template_path, variables, {**wp_meta, "wp_page_id": 404}, WP_CONFIG)


@rsps_lib.activate
def test_raises_on_slug_conflict(template_path, variables, wp_meta):
    # Existing page with same slug but different ID
    rsps_lib.add(rsps_lib.GET, PAGES_URL, json=[{"id": 123, "slug": "spring-2025"}])

    with pytest.raises(PublisherError, match="slug.*already in use"):
        publish_page(template_path, variables, wp_meta, WP_CONFIG)


def test_substitutes_all_variables(template_path, variables, wp_meta):
    """Template substitution works without any HTTP calls."""
    from wp_publisher import _substitute
    result = _substitute(template_path.read_text(), variables)
    assert "Spring 2025" in result
    assert "42" in result  # hero_image_id
    assert "A spring garden." in result
    assert "{{" not in result  # no un-substituted variables remain
```

- [ ] **Step 3: Run to verify failure**

```bash
pytest tests/test_wp_publisher.py -v
```

Expected: `ImportError: No module named 'wp_publisher'`

- [ ] **Step 4: Implement `wp_publisher.py`**

```python
"""
wp_publisher.py
Substitutes {{variables}} in a block template and creates/updates
a WordPress page via the REST API.
"""

import json
import re
from pathlib import Path

import requests
from requests.auth import HTTPBasicAuth


class PublisherError(RuntimeError):
    """Raised when a WP page operation fails."""


def _wp_auth(wp_config: dict) -> HTTPBasicAuth:
    return HTTPBasicAuth(wp_config["user"], wp_config["app_password"])


def _pages_url(wp_config: dict) -> str:
    return f"{wp_config['base_url'].rstrip('/')}/wp/v2/pages"


def _substitute(template: str, variables: dict[str, str]) -> str:
    """Replace all {{key}} placeholders with values from variables dict."""
    def replacer(match: re.Match) -> str:
        key = match.group(1)
        return variables.get(key, match.group(0))  # leave unmatched placeholders intact
    return re.sub(r"\{\{(\w+)\}\}", replacer, template)


def _check_slug_conflict(slug: str, page_id: int | None, wp_config: dict) -> None:
    """Exit with error if slug is already used by a different page."""
    resp = requests.get(
        _pages_url(wp_config),
        params={"slug": slug, "per_page": 1},
        auth=_wp_auth(wp_config),
        timeout=30,
    )
    resp.raise_for_status()
    pages = resp.json()
    if pages and pages[0]["id"] != page_id:
        raise PublisherError(
            f"wp_page_slug '{slug}' is already in use by page ID {pages[0]['id']}. "
            "Update wp_page_id in spec.md to target that page, or choose a different slug."
        )


def publish_page(
    template_path: Path,
    variables: dict[str, str],
    wp_meta: dict,
    wp_config: dict,
) -> dict:
    """
    Substitute variables into the block template and create or update a WP page.

    wp_meta keys: wp_page_title, wp_page_slug, wp_status, wp_page_id (optional)
    Returns: {id, url}
    """
    content = _substitute(template_path.read_text(), variables)
    page_id: int | None = wp_meta.get("wp_page_id")
    slug: str = wp_meta.get("wp_page_slug", "")
    status: str = wp_meta.get("wp_status", "draft")

    # Validate existing page if ID provided
    if page_id:
        check = requests.get(
            f"{_pages_url(wp_config)}/{page_id}",
            auth=_wp_auth(wp_config),
            timeout=30,
        )
        if check.status_code == 404:
            raise PublisherError(
                f"Page ID {page_id} not found in WordPress. "
                "Remove wp_page_id from spec.md to create a new page."
            )
        check.raise_for_status()

    # Check slug conflict (only for creates, or updates where slug changes)
    if slug:
        _check_slug_conflict(slug, page_id, wp_config)

    payload = {
        "title": wp_meta.get("wp_page_title", ""),
        "content": content,
        "status": status,
        "slug": slug,
    }

    if page_id:
        resp = requests.post(
            f"{_pages_url(wp_config)}/{page_id}",
            json=payload,
            auth=_wp_auth(wp_config),
            timeout=60,
        )
    else:
        resp = requests.post(
            _pages_url(wp_config),
            json=payload,
            auth=_wp_auth(wp_config),
            timeout=60,
        )

    if not resp.ok:
        raise PublisherError(
            f"WP page {'update' if page_id else 'create'} failed: "
            f"HTTP {resp.status_code} — {resp.text[:200]}"
        )

    data = resp.json()
    return {"id": data["id"], "url": data.get("link", "")}
```

- [ ] **Step 5: Run tests**

```bash
pytest tests/test_wp_publisher.py -v
```

Expected: all 5 tests PASS.

- [ ] **Step 6: Commit**

```bash
git add wp_publisher.py tests/test_wp_publisher.py tests/fixtures/hero-landing.html
git commit -m "feat: add wp_publisher with template substitution and WP REST API integration"
```

---

## Task 7: `pipeline.py`

**Files:**
- Create: `pipeline.py`
- Create: `tests/test_pipeline.py`

- [ ] **Step 1: Write failing tests**

Create `tests/test_pipeline.py`:

```python
import json
import shutil
import pytest
import responses as rsps_lib
from pathlib import Path
from unittest.mock import patch, MagicMock
from pipeline import run, PipelineError

WP_BASE = "https://example.com"
PAGES_URL = f"{WP_BASE}/wp/v2/pages"
MEDIA_URL = f"{WP_BASE}/wp/v2/media"


@pytest.fixture
def update_dir(tmp_path, fixtures_dir):
    """An update dir with sample spec.md and a templates dir."""
    udir = tmp_path / "2026-03-24 Example"
    udir.mkdir()
    shutil.copy(fixtures_dir / "sample-spec.md", udir / "spec.md")
    tdir = tmp_path / "templates"
    tdir.mkdir()
    shutil.copy(fixtures_dir / "hero-landing.yaml", tdir / "hero-landing.yaml")
    shutil.copy(fixtures_dir / "hero-landing.html", tdir / "hero-landing.html")
    return udir, tdir


@rsps_lib.activate
def test_pipeline_creates_draft_page(update_dir, monkeypatch):
    udir, tdir = update_dir
    env = {
        "FIGMA_TOKEN": "figma-test",
        "FLICKR_API_KEY": "flickr-test",
        "WP_BASE_URL": WP_BASE,
        "WP_USER": "user",
        "WP_APP_PASSWORD": "pass",
    }
    monkeypatch.setattr("os.environ", {**__import__("os").environ, **env})

    # Mock Flickr API
    rsps_lib.add(rsps_lib.GET, "https://www.flickr.com/services/rest/", json={
        "sizes": {"size": [{"label": "Original", "source": "https://farm1.flickr.com/img.jpg", "width": "4000"}]}
    })
    rsps_lib.add(rsps_lib.GET, "https://farm1.flickr.com/img.jpg", body=b"IMGDATA")

    # Mock WP media (no existing)
    rsps_lib.add(rsps_lib.GET, MEDIA_URL, json=[])
    rsps_lib.add(rsps_lib.POST, MEDIA_URL, json={"id": 10, "source_url": f"{WP_BASE}/flickr-12345678.jpg"})
    rsps_lib.add(rsps_lib.POST, f"{MEDIA_URL}/10", json={"id": 10})  # alt text patch

    # Mock WP pages
    rsps_lib.add(rsps_lib.GET, PAGES_URL, json=[])  # no slug conflict
    rsps_lib.add(rsps_lib.POST, PAGES_URL, json={"id": 99, "link": f"{WP_BASE}/?p=99"})

    run(udir, template_dir=tdir)

    manifest = json.loads((udir / "run-manifest.json").read_text())
    assert manifest["page"]["id"] == 99
    assert manifest["status"] == "success"


def test_pipeline_fails_fast_on_missing_spec(tmp_path):
    empty_dir = tmp_path / "empty"
    empty_dir.mkdir()
    with pytest.raises(PipelineError, match="spec.md not found"):
        run(empty_dir)


def test_staging_dir_cleaned_up_on_success(update_dir, monkeypatch):
    udir, tdir = update_dir

    with patch("pipeline._collect_and_upload") as mock_upload, \
         patch("pipeline._publish") as mock_publish:
        mock_upload.return_value = {}
        mock_publish.return_value = {"id": 1, "url": "https://example.com/p/1"}

        # Create a staging dir to verify it gets removed
        staging = udir / "staging"
        staging.mkdir()

        run(udir, template_dir=tdir)

        assert not staging.exists()
```

- [ ] **Step 2: Run to verify failure**

```bash
pytest tests/test_pipeline.py -v
```

Expected: `ImportError: No module named 'pipeline'`

- [ ] **Step 3: Implement `pipeline.py`**

```python
"""
pipeline.py
Orchestrates the full WordPress content pipeline for a given update directory.

Usage:
    python pipeline.py ./updates/2025-04-01\ Spring\ Campaign/
"""

import argparse
import json
import os
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from content_mapper import parse_spec, resolve_assets, SpecError
from flickr_fetcher import fetch_photo, FlickrError
from asset_uploader import upload_assets, UploaderError
from wp_publisher import publish_page, PublisherError

load_dotenv()

TEMPLATES_DIR = Path(__file__).parent / "templates"


class PipelineError(RuntimeError):
    """Raised for pipeline-level errors (missing spec, bad config, etc.)."""


def _load_config() -> dict:
    required = ["WP_BASE_URL", "WP_USER", "WP_APP_PASSWORD"]
    missing = [k for k in required if not os.environ.get(k)]
    if missing:
        raise PipelineError(f"Missing required environment variables: {', '.join(missing)}")
    return {
        "base_url": os.environ["WP_BASE_URL"],
        "user": os.environ["WP_USER"],
        "app_password": os.environ["WP_APP_PASSWORD"],
    }


def _collect_assets(parsed: dict, update_dir: Path, staging_dir: Path) -> None:
    """Collect all assets into staging_dir."""
    asset_refs = parsed["asset_refs"]
    figma_token = os.environ.get("FIGMA_TOKEN")
    flickr_key = os.environ.get("FLICKR_API_KEY")

    for var_name, ref_info in asset_refs.items():
        source = ref_info["source"]

        if source.startswith("flickr:"):
            if not flickr_key:
                raise PipelineError("FLICKR_API_KEY is required for Flickr assets")
            photo_id = source[7:].strip()
            fetch_photo(photo_id, staging_dir, api_key=flickr_key)

        elif source.startswith("figma:"):
            # figma_connector exports to staging_dir; caller must have run it separately
            # or we invoke it here if the canonical file is not present
            canonical_prefix = ref_info["canonical_prefix"]
            matches = list(staging_dir.glob(f"{canonical_prefix}.*"))
            if not matches:
                if not figma_token:
                    raise PipelineError(
                        f"Asset '{source}' not in staging and FIGMA_TOKEN is not set"
                    )
                fm = parsed["frontmatter"]
                import subprocess
                cmd = [
                    sys.executable, str(Path(__file__).parent / "figma_connector.py"),
                    "--file", fm["figma_file"],
                    "--out", str(staging_dir),
                ]
                if fm.get("figma_page"):
                    cmd += ["--page", fm["figma_page"]]
                result = subprocess.run(cmd, capture_output=True, text=True)
                if result.returncode != 0:
                    raise PipelineError(f"figma_connector failed:\n{result.stderr}")

        elif source.startswith("./"):
            local = update_dir / source[2:]
            if not local.exists():
                raise PipelineError(f"Local asset not found: {local}")
            shutil.copy(local, staging_dir / local.name)


def _build_alt_text_map(parsed: dict) -> dict[str, str]:
    """Map canonical filenames to their alt text values."""
    alt_map: dict[str, str] = {}
    variables = parsed["variables"]
    asset_refs = parsed["asset_refs"]
    for var_name, ref_info in asset_refs.items():
        prefix = ref_info["canonical_prefix"]
        alt_key = f"{var_name}_alt"
        alt_map[prefix] = variables.get(alt_key, "")
    return alt_map


def _collect_and_upload(parsed: dict, update_dir: Path, staging_dir: Path, wp_config: dict) -> dict:
    _collect_assets(parsed, update_dir, staging_dir)
    alt_map = _build_alt_text_map(parsed)
    # Resolve prefix-keyed alt_map to actual filenames present in staging
    filename_alt_map: dict[str, str] = {}
    for f in staging_dir.iterdir():
        if not f.is_file():
            continue
        for prefix, alt in alt_map.items():
            if f.name == prefix or f.name.startswith(prefix + "."):
                filename_alt_map[f.name] = alt
    # Pass update_dir explicitly so manifest is written to the update dir, not staging
    return upload_assets(staging_dir, filename_alt_map, wp_config, update_dir=update_dir)


def _publish(parsed: dict, asset_map: dict, template_dir: Path, wp_config: dict) -> dict:
    variables = resolve_assets(parsed, asset_map)
    page_type = parsed["frontmatter"]["page_type"]
    template_path = template_dir / f"{page_type}.html"
    if not template_path.exists():
        raise PipelineError(f"Block template not found: {template_path}")
    return publish_page(template_path, variables, parsed["frontmatter"], wp_config)


def _update_manifest(update_dir: Path, page_result: dict, status: str) -> None:
    manifest_path = update_dir / "run-manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    manifest["page"] = page_result
    manifest["status"] = status
    manifest.setdefault("runs", []).append({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "status": status,
    })
    manifest_path.write_text(json.dumps(manifest, indent=2))


def run(update_dir: Path, template_dir: Path | None = None) -> None:
    """Run the full pipeline for a given update directory."""
    if template_dir is None:
        template_dir = TEMPLATES_DIR

    spec_path = update_dir / "spec.md"
    if not spec_path.exists():
        raise PipelineError(f"spec.md not found in {update_dir}")

    wp_config = _load_config()

    print(f"\nWP Pipeline — {update_dir.name}")
    print("─" * 50)

    # Phase 1: Parse and validate
    print("\n[1/4] Parsing spec.md…")
    parsed = parse_spec(spec_path, template_dir)
    fm = parsed["frontmatter"]
    print(f"  page_type: {fm['page_type']}, status: {fm.get('wp_status', 'draft')}")

    staging_dir = update_dir / "staging"
    staging_dir.mkdir(exist_ok=True)

    try:
        # Phase 2: Collect and upload assets
        print("\n[2/4] Collecting and uploading assets…")
        asset_map = _collect_and_upload(parsed, update_dir, staging_dir, wp_config)
        print(f"  → {len(asset_map)} asset(s) ready")

        # Phase 3: Publish page
        print("\n[3/4] Publishing page…")
        page_result = _publish(parsed, asset_map, template_dir, wp_config)
        print(f"  → Page ID: {page_result['id']}")

        # Phase 4: Finalise
        _update_manifest(update_dir, page_result, "success")
        shutil.rmtree(staging_dir)

        print("\n" + "─" * 50)
        print(f"Done. Draft preview: {page_result['url']}\n")

    except Exception:
        _update_manifest(update_dir, {}, "failed")
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the WP content pipeline for an update directory.")
    parser.add_argument("update_dir", help="Path to the update directory (containing spec.md)")
    args = parser.parse_args()
    update_dir = Path(args.update_dir).resolve()
    try:
        run(update_dir)
    except (PipelineError, SpecError, FlickrError, UploaderError, PublisherError) as exc:
        print(f"\nError: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests**

```bash
pytest tests/test_pipeline.py -v
```

Expected: all 3 tests PASS.

- [ ] **Step 5: Run the full test suite**

```bash
pytest tests/ -v
```

Expected: all tests PASS.

- [ ] **Step 6: Commit**

```bash
git add pipeline.py tests/test_pipeline.py
git commit -m "feat: add pipeline orchestrator with staging dir lifecycle and run-manifest"
```

---

## Task 8: Example template and update directory

**Files:**
- Create: `templates/hero-landing.html`
- Create: `templates/hero-landing.yaml`
- Create: `updates/example/spec.md`

- [ ] **Step 1: Create `templates/hero-landing.yaml`**

```yaml
# templates/hero-landing.yaml
# Variable manifest for the hero-landing page type.
# type: image — paired _alt required; pipeline injects _id and _url after upload
# required: false — omitting the variable is allowed; fallback value used if set

variables:
  - name: hero_heading
    type: text
    required: true

  - name: hero_subheading
    type: text
    required: true

  - name: hero_image
    type: image
    required: true

  - name: hero_image_alt
    type: text
    required: true

  - name: cta_label
    type: text
    required: true

  - name: cta_url
    type: text
    required: true

  - name: feature_heading
    type: text
    required: false
    fallback: ""

  - name: feature_body
    type: text
    required: false
    fallback: ""

  - name: feature_image
    type: image
    required: false

  - name: feature_image_alt
    type: text
    required: false
    fallback: ""
```

- [ ] **Step 2: Create `templates/hero-landing.html`**

```html
<!-- wp:cover {"id":{{hero_image_id}},"url":"{{hero_image_url}}","dimRatio":50,"overlayColor":"vivid-purple","minHeight":600,"minHeightUnit":"px"} -->
<div class="wp-block-cover" style="min-height:600px">
  <span aria-hidden="true" class="wp-block-cover__background has-vivid-purple-background-color has-background-dim-50 has-background-dim"></span>
  <img class="wp-block-cover__image-background wp-image-{{hero_image_id}}" alt="{{hero_image_alt}}" src="{{hero_image_url}}" data-object-fit="cover"/>
  <div class="wp-block-cover__inner-container">
    <!-- wp:heading {"level":1,"textColor":"white","fontSize":"x-large"} -->
    <h1 class="wp-block-heading has-white-color has-text-color has-x-large-font-size">{{hero_heading}}</h1>
    <!-- /wp:heading -->
    <!-- wp:paragraph {"textColor":"white"} -->
    <p class="has-white-color has-text-color">{{hero_subheading}}</p>
    <!-- /wp:paragraph -->
    <!-- wp:buttons {"layout":{"type":"flex","justifyContent":"left"}} -->
    <div class="wp-block-buttons">
      <!-- wp:button {"backgroundColor":"white","textColor":"vivid-purple","style":{"border":{"radius":"30px"}}} -->
      <div class="wp-block-button">
        <a class="wp-block-button__link has-vivid-purple-color has-white-background-color has-text-color has-background wp-element-button" href="{{cta_url}}" style="border-radius:30px">{{cta_label}}</a>
      </div>
      <!-- /wp:button -->
    </div>
    <!-- /wp:buttons -->
  </div>
</div>
<!-- /wp:cover -->
```

- [ ] **Step 3: Create `updates/example/spec.md`**

```markdown
---
page_type: hero-landing
figma_file: REPLACE_WITH_FIGMA_FILE_KEY
figma_page: Homepage
wp_page_title: Example Pipeline Page
wp_page_slug: example-pipeline-page
wp_status: draft
---

## hero_heading
At the forefront of digital frontline solutions

## hero_subheading
You know the challenges of frontline work. We know the digital tools that can help you solve them.

## hero_image
flickr:REPLACE_WITH_FLICKR_PHOTO_ID

## hero_image_alt
REPLACE WITH: A description of the hero image for screen readers.

## cta_label
Contact Us

## cta_url
https://www.dimagi.com/contact/
```

- [ ] **Step 4: Verify templates load correctly**

```bash
python -c "
from pathlib import Path
import yaml
m = yaml.safe_load(Path('templates/hero-landing.yaml').read_text())
print('Variables:', [v['name'] for v in m['variables']])
print('Template preview:', Path('templates/hero-landing.html').read_text()[:100])
"
```

Expected: prints variable names and first line of template without error.

- [ ] **Step 5: Commit**

```bash
git add templates/ updates/
git commit -m "feat: add hero-landing block template and example update directory"
```

---

## Task 9: Final check — run full test suite

- [ ] **Step 1: Run all tests**

```bash
pytest tests/ -v
```

Expected: all tests PASS, zero failures.

- [ ] **Step 2: Verify pipeline --help**

```bash
python pipeline.py --help
```

Expected: prints usage showing `update_dir` argument.

- [ ] **Step 3: Final commit**

```bash
git add .
git commit -m "feat: complete wp-pipeline v1 implementation"
```
