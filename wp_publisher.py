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
    if pages and (page_id is None or int(pages[0]["id"]) != int(page_id)):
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
    raw_id = wp_meta.get("wp_page_id")
    try:
        page_id: int | None = int(raw_id) if raw_id is not None else None
    except (TypeError, ValueError) as exc:
        raise PublisherError(f"Invalid wp_page_id: {raw_id!r}") from exc
    slug: str = wp_meta.get("wp_page_slug", "")
    status: str = wp_meta.get("wp_status", "draft")

    # Validate existing page if ID provided
    if page_id is not None:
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

    if page_id is not None:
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
            f"WP page {'update' if page_id is not None else 'create'} failed: "
            f"HTTP {resp.status_code} — {resp.text[:200]}"
        )

    try:
        data = resp.json()
    except Exception as exc:
        raise PublisherError(
            f"WP returned non-JSON response after {'update' if page_id is not None else 'create'}"
        ) from exc
    return {"id": data["id"], "url": data.get("link", "")}
