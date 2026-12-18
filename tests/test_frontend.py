"""Check the browser entry point and its same-origin assets through Flask."""

from html.parser import HTMLParser

import pytest

from app.detector.email_parser import MAX_BYTES


class Page(HTMLParser):
    def __init__(self, markup):
        super().__init__()
        self.elements = {}
        self.assets = set()
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if "id" in attributes:
            key = attributes["id"]
            assert key not in self.elements, f"Duplicate element ID: {key}"
            self.elements[key] = attributes
        if tag in {"script", "img"}:
            self.assets.add(attributes["src"])
        if tag == "link":
            self.assets.add(attributes["href"])


@pytest.fixture
def page(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.mimetype == "text/html"
    return Page(response.get_data(as_text=True))


def test_scanner_form_matches_api(page):
    form = page.elements["scanner"]
    assert form["action"] == "/api/scan"
    assert form["method"] == "post"
    assert int(form["data-limit"]) == MAX_BYTES
    assert form["autocomplete"] == "off"
    picker = page.elements["file-input"]
    assert picker["type"] == "file"
    assert set(picker["accept"].split(",")) == {".txt", ".eml"}
    assert "multiple" not in picker
    assert page.elements["email-text"]["spellcheck"] == "false"
    assert page.elements["health"]["data-url"] == "/health"


def test_initial_page_has_no_scan_or_selected_message(page):
    elements = page.elements
    assert elements["upload-mode"]["aria-pressed"] == "true"
    assert elements["paste-mode"]["aria-pressed"] == "false"
    for key in ("selection", "paste-panel", "error", "report", "timing"):
        assert "hidden" in elements[key]
    assert "disabled" in elements["submit"]
    assert "hidden" not in elements["empty-state"]
    assert elements["error"]["role"] == "alert"
    assert elements["announcement"]["role"] == "status"
    assert {"score", "arc", "risk-level", "duration", "warnings", "findings",
            "performed", "unavailable"} <= elements.keys()


@pytest.mark.parametrize("path, types", [
    ("/static/scanner.css", {"text/css"}),
    ("/static/scanner.js", {"text/javascript", "application/javascript"}),
    ("/static/phishguard.svg", {"image/svg+xml"}),
    ("/static/history.css", {"text/css"}),
    ("/static/history.js", {"text/javascript", "application/javascript"}),
    ("/static/radar.svg", {"image/svg+xml"}),
])
def test_local_assets(client, page, path, types):
    assert path in page.assets
    assert all(url.startswith("/static/") for url in page.assets)
    with client.get(path) as asset:
        assert asset.status_code == 200
        assert asset.mimetype in types
        assert asset.get_data()


@pytest.mark.parametrize("asset", ["scanner.js", "history.js"])
def test_browser_code_avoids_html_insertion_and_persistent_storage(client, asset):
    with client.get("/static/" + asset) as response:
        source = response.get_data(as_text=True)
    for unsafe in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write",
                   "localStorage", "sessionStorage", "indexedDB", "document.cookie"):
        assert unsafe not in source


def test_history_view_uses_local_endpoints(page):
    history = page.elements["history-view"]
    assert history["data-list"] == "/api/history"
    assert history["data-stats"] == "/api/stats"
    assert "hidden" in history
    assert page.elements["history-link"]["href"] == "#history"
    assert {"total-scans", "high-count", "critical-count", "avg-duration",
            "history-rows", "previous-page", "next-page"} <= page.elements.keys()
