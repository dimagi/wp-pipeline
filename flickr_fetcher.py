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
    with dest.open("wb") as fh:
        for chunk in img_resp.iter_content(chunk_size=65536):
            fh.write(chunk)
    return dest
