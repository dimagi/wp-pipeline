"""
figma_connector.py
Extracts design tokens, component specs, assets, and text
from a Figma file via the REST API.

Usage:
    python figma_connector.py --file <FIGMA_FILE_KEY> --out ./output

Outputs:
    output/tokens.json       — colors, typography, spacing
    output/tokens.css        — CSS custom properties
    output/components.json   — component specs and layout
    output/text.json         — all text content by node
    output/assets/           — exported PNG/SVG images
    output/assets/manifest.json

Requirements:
    pip install requests python-dotenv
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = "https://api.figma.com/v1"


# ─── CLI args ──────────────────────────────────────────────────────────────

def parse_args():
    parser = argparse.ArgumentParser(description="Extract design data from a Figma file.")
    parser.add_argument("--file",  required=True, help="Figma file key (from the URL)")
    parser.add_argument("--out",   default="./figma-output", help="Output directory")
    parser.add_argument("--page",  default=None, help="Extract a specific page by name")
    parser.add_argument("--scale", default=2.0, type=float, help="Export scale for raster assets (default: 2)")
    return parser.parse_args()


# ─── Figma API client ──────────────────────────────────────────────────────

class FigmaClient:
    def __init__(self, token: str, file_key: str):
        self.file_key = file_key
        self.session = requests.Session()
        self.session.headers.update({"X-Figma-Token": token})

    def get(self, endpoint: str) -> dict:
        url = f"{BASE_URL}{endpoint}"
        resp = self.session.get(url)
        resp.raise_for_status()
        return resp.json()

    def get_file(self) -> dict:
        return self.get(f"/files/{self.file_key}")

    def get_nodes(self, node_ids: list[str]) -> dict:
        ids = ",".join(node_ids)
        return self.get(f"/files/{self.file_key}/nodes?ids={ids}")

    def get_image_urls(self, node_ids: list[str], fmt: str, scale: float) -> dict:
        ids = ",".join(node_ids)
        scale_param = f"&scale={scale}" if fmt != "svg" else ""
        data = self.get(f"/images/{self.file_key}?ids={ids}&format={fmt}{scale_param}")
        return data.get("images", {})

    def download(self, url: str, dest: Path):
        """Download a file, following redirects (Figma exports redirect to S3)."""
        resp = self.session.get(url, stream=True, allow_redirects=True)
        resp.raise_for_status()
        dest.write_bytes(resp.content)


# ─── Color helpers ─────────────────────────────────────────────────────────

def rgba_to_hex(color: dict) -> str:
    r, g, b = (round(color[c] * 255) for c in ("r", "g", "b"))
    a = color.get("a", 1)
    hex_str = f"#{r:02X}{g:02X}{b:02X}"
    if a < 1:
        hex_str += f"{round(a * 255):02X}"
    return hex_str


def rgba_to_css(color: dict) -> str:
    a = color.get("a", 1)
    if a == 1:
        return rgba_to_hex(color)
    r, g, b = (round(color[c] * 255) for c in ("r", "g", "b"))
    return f"rgba({r}, {g}, {b}, {a:.2f})"


# ─── Token extraction ──────────────────────────────────────────────────────

def extract_styles(styles_map: dict, raw_nodes: dict) -> dict:
    """Extract named color, typography, and effect styles."""
    tokens = {"colors": {}, "typography": {}, "effects": {}}

    for style_id, style_meta in styles_map.items():
        name = style_meta["name"]
        style_type = style_meta["styleType"]
        node = raw_nodes.get(style_id, {})
        doc = node.get("document", {})

        if style_type == "FILL":
            fills = doc.get("fills", [])
            if fills and fills[0].get("type") == "SOLID":
                color = fills[0]["color"]
                tokens["colors"][name] = {
                    "hex":  rgba_to_hex(color),
                    "css":  rgba_to_css(color),
                    "rgba": color,
                }

        elif style_type == "TEXT":
            style = doc.get("style", {})
            if style:
                text_case = style.get("textCase", "")
                tokens["typography"][name] = {
                    "fontFamily":     style.get("fontFamily"),
                    "fontWeight":     style.get("fontWeight"),
                    "fontSize":       style.get("fontSize"),
                    "lineHeightPx":   style.get("lineHeightPx"),
                    "lineHeightUnit": style.get("lineHeightUnit"),
                    "letterSpacing":  style.get("letterSpacing"),
                    "textTransform":  (
                        "uppercase" if text_case == "UPPER" else
                        "lowercase" if text_case == "LOWER" else
                        "none"
                    ),
                }

        elif style_type == "EFFECT":
            effects = doc.get("effects", [])
            if effects:
                fx = effects[0]
                tokens["effects"][name] = {
                    "type":   fx.get("type"),
                    "radius": fx.get("radius"),
                    "color":  rgba_to_css(fx["color"]) if fx.get("color") else None,
                    "offset": fx.get("offset"),
                    "spread": fx.get("spread"),
                }

    return tokens


# ─── Node tree walker ──────────────────────────────────────────────────────

def walk_nodes(node: dict, result: dict = None, depth: int = 0) -> dict:
    """
    Recursively walk the Figma node tree.
    Collects component metadata, layout hints, and text content.
    """
    if result is None:
        result = {"components": [], "text": [], "spacing_values": set()}

    if not node:
        return result

    node_type = node.get("type")

    # Top-level frames and components → component spec
    if node_type in ("FRAME", "COMPONENT") and depth <= 2:
        padding = {
            "top":    node.get("paddingTop"),
            "right":  node.get("paddingRight"),
            "bottom": node.get("paddingBottom"),
            "left":   node.get("paddingLeft"),
        }
        gap = node.get("itemSpacing")

        # Collect spacing values for later scale derivation
        for v in [*padding.values(), gap]:
            if v:
                result["spacing_values"].add(v)

        fills = [
            rgba_to_css(f["color"]) if f.get("type") == "SOLID" else f.get("type")
            for f in node.get("fills", [])
            if f.get("visible", True)
        ]

        children_preview = [
            {"id": c["id"], "name": c["name"], "type": c["type"]}
            for c in node.get("children", [])[:20]
        ]

        bbox = node.get("absoluteBoundingBox", {})
        result["components"].append({
            "id":     node["id"],
            "name":   node["name"],
            "type":   node_type,
            "width":  bbox.get("width"),
            "height": bbox.get("height"),
            "layout": {
                "direction": node.get("layoutMode"),
                "padding":   padding,
                "gap":       gap,
                "alignment": node.get("primaryAxisAlignItems"),
                "fills":     fills,
            },
            "children": children_preview,
        })

    # Text nodes
    elif node_type == "TEXT":
        style = node.get("style", {})
        fills = node.get("fills", [])
        color = rgba_to_css(fills[0]["color"]) if fills and fills[0].get("color") else None

        result["text"].append({
            "id":      node["id"],
            "name":    node["name"],
            "content": node.get("characters"),
            "style": {
                "fontFamily": style.get("fontFamily"),
                "fontWeight": style.get("fontWeight"),
                "fontSize":   style.get("fontSize"),
                "color":      color,
                "textAlign":  style.get("textAlignHorizontal"),
                "lineHeight": style.get("lineHeightPx"),
            },
        })

    # Recurse into children
    for child in node.get("children", []):
        walk_nodes(child, result, depth + 1)

    return result


# ─── Collect exportable nodes ──────────────────────────────────────────────

def collect_export_nodes(node: dict, exports: list = None, depth: int = 0) -> list:
    """
    Find nodes marked for export, plus top-level frames as fallback exports.
    """
    if exports is None:
        exports = []

    export_settings = node.get("exportSettings", [])

    if export_settings:
        exports.append({
            "id":       node["id"],
            "name":     node["name"],
            "settings": export_settings,
        })
    elif node.get("type") in ("FRAME", "COMPONENT") and depth <= 1:
        exports.append({
            "id":   node["id"],
            "name": node["name"],
            "settings": [{
                "format": "PNG",
                "suffix": "",
                "constraint": {"type": "SCALE", "value": 2},
            }],
        })

    for child in node.get("children", []):
        collect_export_nodes(child, exports, depth + 1)

    return exports


# ─── CSS generator ─────────────────────────────────────────────────────────

def tokens_to_css(tokens: dict) -> str:
    lines = [":root {"]

    for name, val in tokens["colors"].items():
        var = "--color-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        lines.append(f"  {var}: {val['css']};")

    for name, val in tokens["typography"].items():
        base = "--type-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        if val.get("fontFamily"):
            lines.append(f"  {base}-family: '{val['fontFamily']}', sans-serif;")
        if val.get("fontSize"):
            lines.append(f"  {base}-size: {val['fontSize']}px;")
        if val.get("fontWeight"):
            lines.append(f"  {base}-weight: {val['fontWeight']};")
        if val.get("lineHeightPx"):
            lines.append(f"  {base}-line-height: {val['lineHeightPx']}px;")

    lines.append("}")
    return "\n".join(lines)


# ─── Helpers ───────────────────────────────────────────────────────────────

def figma_filename(name: str, fmt: str) -> str:
    """Return canonical filename: figma-{slug}.{fmt}"""
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return f"figma-{slug}.{fmt}"


def write_json(filepath: Path, data):
    filepath.write_text(json.dumps(data, indent=2))
    print(f"  ✓ wrote {filepath}")


# ─── Main ──────────────────────────────────────────────────────────────────

def main():
    args = parse_args()

    token = os.getenv("FIGMA_TOKEN")
    if not token:
        print("Error: FIGMA_TOKEN environment variable not set.")
        print("  Get a token: https://www.figma.com/developers/api#access-tokens")
        sys.exit(1)

    out_dir = Path(args.out)
    assets_dir = out_dir / "assets"
    out_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    client = FigmaClient(token, args.file)

    print(f"\nFigma connector — file: {args.file}")
    print("─" * 50)

    # 1. Fetch file tree
    print("\n[1/4] Fetching Figma file tree…")
    file_data = client.get_file()

    pages = file_data["document"]["children"]
    if args.page:
        pages = [p for p in pages if p["name"] == args.page]
        if not pages:
            available = ", ".join(p["name"] for p in file_data["document"]["children"])
            print(f'Error: Page "{args.page}" not found. Available: {available}')
            sys.exit(1)

    print(f"  Found {len(pages)} page(s): {', '.join(p['name'] for p in pages)}")

    # 2. Extract design tokens
    print("\n[2/4] Extracting design tokens…")
    styles_map = file_data.get("styles", {})
    tokens = {"colors": {}, "typography": {}, "effects": {}}

    if styles_map:
        node_data = client.get_nodes(list(styles_map.keys()))
        tokens = extract_styles(styles_map, node_data.get("nodes", {}))

    # Walk pages for components, text, and spacing values
    all_components, all_text, all_spacing = [], [], set()
    for page in pages:
        walked = walk_nodes(page)
        all_components.extend(walked["components"])
        all_text.extend(walked["text"])
        all_spacing.update(walked["spacing_values"])

    # Derive spacing scale
    tokens["spacing"] = {
        f"space-{i + 1}": f"{v}px"
        for i, v in enumerate(sorted(all_spacing))
    }

    write_json(out_dir / "tokens.json", tokens)
    (out_dir / "tokens.css").write_text(tokens_to_css(tokens))
    print(f"  ✓ wrote {out_dir / 'tokens.css'}")
    print(
        f"  → {len(tokens['colors'])} colors, "
        f"{len(tokens['typography'])} type styles, "
        f"{len(tokens['spacing'])} spacing values"
    )

    # 3. Write component specs and text
    print("\n[3/4] Writing component specs and text content…")
    write_json(out_dir / "components.json", all_components)
    write_json(out_dir / "text.json", all_text)
    print(f"  → {len(all_components)} components, {len(all_text)} text nodes")

    # 4. Export assets
    print("\n[4/4] Exporting image assets…")
    export_nodes = []
    for page in pages:
        collect_export_nodes(page, export_nodes)

    if not export_nodes:
        print("  No exportable nodes found.")
    else:
        # Group nodes by format for batched API calls
        by_format: dict[str, list] = {}
        for n in export_nodes:
            fmt = n["settings"][0].get("format", "PNG").lower()
            by_format.setdefault(fmt, []).append(n)

        asset_manifest = []

        for fmt, nodes in by_format.items():
            node_ids = [n["id"] for n in nodes]
            image_urls = client.get_image_urls(node_ids, fmt, args.scale)

            for node in nodes:
                url = image_urls.get(node["id"])
                if not url:
                    print(f"  ⚠ no URL returned for \"{node['name']}\"")
                    continue

                filename = figma_filename(node["name"], fmt)
                dest = assets_dir / filename

                print(f"  ↓ {filename} … ", end="", flush=True)
                client.download(url, dest)
                print("done")

                asset_manifest.append({
                    "id":       node["id"],
                    "name":     node["name"],
                    "filename": filename,
                    "format":   fmt,
                    "filepath": str(dest),
                })

        write_json(assets_dir / "manifest.json", asset_manifest)

    # Summary
    print("\n" + "─" * 50)
    print("Extraction complete. Output files:")
    print(f"  {out_dir}/tokens.json       — design tokens")
    print(f"  {out_dir}/tokens.css        — CSS custom properties")
    print(f"  {out_dir}/components.json   — component specs")
    print(f"  {out_dir}/text.json         — text content")
    print(f"  {out_dir}/assets/           — exported images")
    print(f"  {out_dir}/assets/manifest.json")
    print("\nNext step: run content_mapper.py to prepare WordPress payload.\n")


if __name__ == "__main__":
    main()
