import json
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
    body = json.loads(posted.body)
    assert "Spring 2025" in body["content"]
    assert body["status"] == "draft"
    assert body["slug"] == "spring-2025"


@rsps_lib.activate
def test_updates_existing_page_by_id(template_path, variables, wp_meta):
    wp_meta_with_id = {**wp_meta, "wp_page_id": 99}
    rsps_lib.add(rsps_lib.GET, PAGES_URL, json=[])  # slug not in use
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


@rsps_lib.activate
def test_raises_on_publish_failure(template_path, variables, wp_meta):
    rsps_lib.add(rsps_lib.GET, PAGES_URL, json=[])  # slug check: no conflict
    rsps_lib.add(rsps_lib.POST, PAGES_URL, status=500, body="Internal Server Error")

    with pytest.raises(PublisherError, match="WP page create failed"):
        publish_page(template_path, variables, wp_meta, WP_CONFIG)


@rsps_lib.activate
def test_raises_on_slug_conflict_during_update(template_path, variables, wp_meta):
    wp_meta_with_id = {**wp_meta, "wp_page_id": 99}
    # Page 99 exists
    rsps_lib.add(rsps_lib.GET, f"{PAGES_URL}/99", json={"id": 99})
    # But slug belongs to page 123 (different ID)
    rsps_lib.add(rsps_lib.GET, PAGES_URL, json=[{"id": 123, "slug": "spring-2025"}])

    with pytest.raises(PublisherError, match="slug.*already in use"):
        publish_page(template_path, variables, wp_meta_with_id, WP_CONFIG)
