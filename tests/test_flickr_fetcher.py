import pytest
import responses as rsps_lib
from pathlib import Path
from flickr_fetcher import fetch_photo, FlickrError


FLICKR_API = "https://www.flickr.com/services/rest/"


@rsps_lib.activate
def test_fetch_downloads_largest_jpeg(tmp_path):
    # Mock sizes API
    rsps_lib.add(
        rsps_lib.GET,
        FLICKR_API,
        json={
            "sizes": {
                "size": [
                    {"label": "Small", "source": "https://farm1.static.flickr.com/small.jpg", "width": "320"},
                    {"label": "Original", "source": "https://farm1.static.flickr.com/original.jpg", "width": "4000"},
                    {"label": "Large", "source": "https://farm1.static.flickr.com/large.jpg", "width": "1024"},
                ]
            }
        },
    )
    # Mock image download
    rsps_lib.add(rsps_lib.GET, "https://farm1.static.flickr.com/original.jpg", body=b"IMGDATA")

    result = fetch_photo("12345678", tmp_path, api_key="test-key")

    assert result.name == "flickr-12345678.jpg"
    assert result.read_bytes() == b"IMGDATA"


@rsps_lib.activate
def test_fetch_uses_extension_from_url(tmp_path):
    rsps_lib.add(
        rsps_lib.GET,
        FLICKR_API,
        json={
            "sizes": {
                "size": [
                    {"label": "Original", "source": "https://farm1.static.flickr.com/original.png", "width": "4000"},
                ]
            }
        },
    )
    rsps_lib.add(rsps_lib.GET, "https://farm1.static.flickr.com/original.png", body=b"PNGDATA")

    result = fetch_photo("99999", tmp_path, api_key="test-key")
    assert result.suffix == ".png"
    assert result.name == "flickr-99999.png"


@rsps_lib.activate
def test_fetch_raises_on_api_error(tmp_path):
    rsps_lib.add(rsps_lib.GET, FLICKR_API, status=500)
    with pytest.raises(FlickrError, match="Flickr API error"):
        fetch_photo("badid", tmp_path, api_key="test-key")


@rsps_lib.activate
def test_fetch_raises_on_no_sizes(tmp_path):
    rsps_lib.add(rsps_lib.GET, FLICKR_API, json={"sizes": {"size": []}})
    with pytest.raises(FlickrError, match="No sizes"):
        fetch_photo("empty", tmp_path, api_key="test-key")
