"""Static files are cached for long, which is only safe when every link is versioned."""

import re
from pathlib import Path

import pytest
from litestar.testing import AsyncTestClient

TEMPLATES = Path("src/templates")


@pytest.mark.asyncio
async def test_static_files_are_cached_for_a_year(test_client: AsyncTestClient) -> None:
    """Browsers keep CSS and JS without asking again (no round trip per file)."""
    response = await test_client.get("/static/css/shopping.css?v=1")

    assert response.status_code == 200
    cache = response.headers["cache-control"]
    assert "max-age=31536000" in cache
    assert "immutable" in cache


@pytest.mark.asyncio
async def test_htmx_is_served_by_the_app(test_client: AsyncTestClient) -> None:
    """No request to an outside CDN on every page load."""
    page = await test_client.get("/")

    assert "unpkg.com" not in page.text
    assert "/static/vendor/htmx/htmx.min.js?v=" in page.text
    assert Path("src/static/vendor/htmx/LICENSE").exists()


def test_every_static_link_in_templates_is_versioned() -> None:
    """A /static/ link without static_url() would stay stale for a year."""
    unversioned = []
    for template in TEMPLATES.rglob("*.html"):
        text = template.read_text(encoding="utf-8")
        for match in re.finditer(r"/static/([^\"'\s]*)", text):
            if not match.group(1).startswith("{{"):
                unversioned.append(f"{template}: {match.group(0)}")

    assert unversioned == []
