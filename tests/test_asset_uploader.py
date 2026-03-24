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
    _make_image(tmp_path, "flickr-111.jpg")
    # No existing media
    rsps_lib.add(rsps_lib.GET, MEDIA_URL, json=[])
    # Upload succeeds
    rsps_lib.add(rsps_lib.POST, MEDIA_URL, json={"id": 42, "source_url": "https://example.com/wp-content/uploads/flickr-111.jpg"})
    rsps_lib.add(rsps_lib.POST, f"{MEDIA_URL}/42", json={"id": 42})

    result = upload_assets(tmp_path, {"flickr-111.jpg": "A test image"}, WP_CONFIG)

    assert result["flickr-111.jpg"]["id"] == 42
    assert "flickr-111.jpg" in result["flickr-111.jpg"]["url"]


@rsps_lib.activate
def test_deduplicates_existing_file(tmp_path):
    _make_image(tmp_path, "flickr-222.jpg")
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
    _make_image(staging, "figma-hero.png")
    rsps_lib.add(rsps_lib.GET, MEDIA_URL, json=[])
    rsps_lib.add(rsps_lib.POST, MEDIA_URL, json={"id": 10, "source_url": "https://example.com/figma-hero.png"})
    rsps_lib.add(rsps_lib.POST, f"{MEDIA_URL}/10", json={"id": 10})

    upload_assets(staging, {"figma-hero.png": "Hero image"}, WP_CONFIG, update_dir=tmp_path)

    # Manifest is written to update_dir (tmp_path), NOT to staging/
    manifest = json.loads((tmp_path / "run-manifest.json").read_text())
    assert manifest["assets"]["figma-hero.png"]["id"] == 10


@rsps_lib.activate
def test_raises_on_upload_failure(tmp_path):
    _make_image(tmp_path, "bad.jpg")
    rsps_lib.add(rsps_lib.GET, MEDIA_URL, json=[])
    rsps_lib.add(rsps_lib.POST, MEDIA_URL, status=500)

    with pytest.raises(UploaderError, match="Failed to upload"):
        upload_assets(tmp_path, {"bad.jpg": "Bad image"}, WP_CONFIG)


@rsps_lib.activate
def test_skips_file_already_in_manifest(tmp_path):
    img = _make_image(tmp_path, "flickr-333.jpg")
    # Pre-populate manifest
    manifest = {"assets": {"flickr-333.jpg": {"id": 55, "url": "https://example.com/flickr-333.jpg"}}, "page": None, "runs": []}
    (tmp_path / "run-manifest.json").write_text(json.dumps(manifest))

    result = upload_assets(tmp_path, {"flickr-333.jpg": "Already uploaded"}, WP_CONFIG, update_dir=tmp_path)

    assert result["flickr-333.jpg"]["id"] == 55
    # No HTTP calls at all
    assert len(rsps_lib.calls) == 0
