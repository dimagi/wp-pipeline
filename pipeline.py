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
import subprocess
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
    """Map canonical filename prefixes to their alt text values."""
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
    manifest: dict = {}
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text())
        except json.JSONDecodeError:
            manifest = {}  # start fresh if manifest is corrupt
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

    try:
        staging_dir.mkdir(exist_ok=True)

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
        try:
            _update_manifest(update_dir, {}, "failed")
        except Exception as manifest_err:
            print(f"  Warning: could not update run-manifest.json: {manifest_err}", file=sys.stderr)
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
