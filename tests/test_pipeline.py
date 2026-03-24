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
    monkeypatch.setenv("FIGMA_TOKEN", "figma-test")
    monkeypatch.setenv("FLICKR_API_KEY", "flickr-test")
    monkeypatch.setenv("WP_BASE_URL", WP_BASE)
    monkeypatch.setenv("WP_USER", "user")
    monkeypatch.setenv("WP_APP_PASSWORD", "pass")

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
    monkeypatch.setenv("WP_BASE_URL", "https://example.com")
    monkeypatch.setenv("WP_USER", "user")
    monkeypatch.setenv("WP_APP_PASSWORD", "pass")

    with patch("pipeline._collect_and_upload") as mock_upload, \
         patch("pipeline._publish") as mock_publish:
        mock_upload.return_value = {}
        mock_publish.return_value = {"id": 1, "url": "https://example.com/p/1"}

        # Create a staging dir to verify it gets removed
        staging = udir / "staging"
        staging.mkdir()

        run(udir, template_dir=tdir)

        assert not staging.exists()


def test_manifest_updated_on_failure(update_dir, monkeypatch):
    udir, tdir = update_dir
    monkeypatch.setenv("WP_BASE_URL", "https://example.com")
    monkeypatch.setenv("WP_USER", "user")
    monkeypatch.setenv("WP_APP_PASSWORD", "pass")

    with patch("pipeline._collect_and_upload") as mock_upload, \
         patch("pipeline._publish") as mock_publish:
        mock_upload.return_value = {}
        mock_publish.side_effect = RuntimeError("publish failed")

        with pytest.raises(RuntimeError, match="publish failed"):
            run(udir, template_dir=tdir)

    manifest = json.loads((udir / "run-manifest.json").read_text())
    assert manifest["status"] == "failed"
