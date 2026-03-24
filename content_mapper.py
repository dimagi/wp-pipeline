"""
content_mapper.py
Parses a spec.md file and returns a variable dict for template substitution.

Two-phase usage:
  parsed = parse_spec(spec_path, template_dir)
  variables = resolve_assets(parsed, asset_map)
"""

import re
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
    # This branch is unreachable: _is_asset_ref guarantees only known prefixes reach here.
    raise AssertionError(f"Unreachable: unexpected asset source ref {source_ref!r}")  # pragma: no cover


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
        "image_vars": sorted(image_var_names),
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
        matched = next(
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
