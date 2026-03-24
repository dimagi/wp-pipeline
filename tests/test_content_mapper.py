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
