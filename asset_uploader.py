"""
asset_uploader.py
Uploads staged assets to the WordPress media library via the REST API.
Deduplicates by canonical filename before uploading.
Updates run-manifest.json in the update directory.
"""

import json
import mimetypes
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
        if src.endswith(f"/{filename}"):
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
    # Set alt text via POST to the media item
    alt_resp = requests.post(
        f"{_media_url(wp_config)}/{attachment_id}",
        json={"alt_text": alt_text},
        auth=_wp_auth(wp_config),
        timeout=30,
    )
    alt_resp.raise_for_status()
    return {"id": attachment_id, "url": data["source_url"]}


def _load_manifest(update_dir: Path) -> dict:
    manifest_path = update_dir / "run-manifest.json"
    if manifest_path.exists():
        try:
            return json.loads(manifest_path.read_text())
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"Corrupt run-manifest.json in {update_dir}: {exc}"
            ) from exc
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
        try:
            existing = _find_existing(filename, wp_config)
        except requests.HTTPError as exc:
            raise UploaderError(
                f"Failed to search media library for '{filename}': {exc}"
            ) from exc
        if existing:
            asset_map[filename] = existing
        else:
            alt = alt_text_map.get(filename, "")
            asset_map[filename] = _upload_file(filepath, alt, wp_config)

    manifest["assets"] = asset_map
    _save_manifest(update_dir, manifest)
    return asset_map
