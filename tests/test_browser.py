"""Browser limits. The window tests need BROWSER_EXECUTABLE to point to a Chromium."""

from __future__ import annotations

import os
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

import services.browser_service as module
from config import settings
from net import why_blocked
from services.browser_service import BrowserService, _is_final


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/in/x", "https://LINKEDIN.com./", "https://lnkd.in/a",
        "http://127.0.0.1:8787/", "http://localhost/", "http://[::1]/", "http://192.168.1.1/",
        "http://169.254.169.254/", "file:///etc/passwd", "javascript:alert(1)", "http://2130706433/",
    ],
)
def test_blocked_addresses(url):
    assert why_blocked(url)


def test_open_addresses():
    assert why_blocked("https://example.com/", resolve=False) is None
    assert why_blocked("https://notlinkedin.com/", resolve=False) is None


@pytest.mark.parametrize(
    "label, submits, final",
    [
        ("Submit application", True, True), ("Send", False, True), ("Apply", True, True), ("", True, True),
        ("Pay now", False, True), ("Continue and submit", True, True), ("Next", True, False),
        ("Search", True, False), ("Apply now", False, False), ("Accept all cookies", False, False),
        ("Accept offer", False, True),
    ],
)
def test_final_buttons(label, submits, final):
    about = {"tag": "BUTTON", "type": "submit", "href": "", "label": label, "submits": submits}
    assert _is_final(about) is final


FORM = b"""<title>Apply</title><h1>AI intern</h1><iframe src="/form" width=600 height=500></iframe>
<a href="https://www.linkedin.com/company/x">Our LinkedIn</a>"""
INNER = b"""<form method="post" action="/done"><label>Full name <input name="n" required></label>
<label>City <select name="c"><option>Chennai</option><option>Coimbatore</option></select></label>
<label>Password <input type="password" name="p"></label><label>Resume <input type="file" name="f"></label>
<label><input type="checkbox" name="ok"> I can relocate</label>
<button type="button" onclick="document.body.append('step two')">Next</button>
<button>Submit application</button></form>"""


@pytest.fixture
def site():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            body = INNER if self.path == "/form" else FORM
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            server.posts += 1
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"thanks")

    server = HTTPServer(("127.0.0.1", 0), Handler)
    server.posts = 0
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()


@pytest.mark.skipif(not os.environ.get("BROWSER_EXECUTABLE"), reason="needs a browser")
def test_fill_a_job_form(site, tmp_path, monkeypatch):
    base = f"http://127.0.0.1:{site.server_address[1]}/"
    monkeypatch.setattr(
        module, "why_blocked",
        lambda url, resolve=True: None if url.startswith(base) else why_blocked(url, resolve),
    )
    monkeypatch.setattr(settings, "BROWSER_PROFILE_DIR", tmp_path / "profile")
    monkeypatch.setattr(settings, "UPLOADS_DIR", tmp_path)
    (tmp_path / "cv.pdf").write_bytes(b"%PDF")
    browser = BrowserService(headless=True)
    try:
        assert "LinkedIn is blocked" in browser.open("linkedin.com/feed")["message"]
        page = browser.open(base)
        assert page["success"], page
        items = {i["label"]: i["ref"] for i in page["items"]}
        assert "AI intern" in page["text"]
        assert browser.fill(items["Full name"], "Asha")["success"]
        assert browser.fill(items["City"], "Coimbatore")["success"]
        assert browser.fill(items["I can relocate"], "yes")["success"]
        assert not browser.fill(items["Password"], "hunter2")["success"]
        assert browser.upload(items["Resume"], "cv.pdf")["success"]
        assert "blocked" in browser.click(items["Our LinkedIn"])["message"]
        after = browser.click(items["Next"])
        assert "step two" in after["text"]
        values = {i["label"]: i.get("value", i.get("checked")) for i in after["items"]}
        assert values["Full name"] == "Asha" and values["City"] == "Coimbatore"
        assert values["I can relocate"] is True
        submit = next(i["ref"] for i in after["items"] if i["label"] == "Submit application")
        assert "Ask the user" in browser.click(submit)["message"] and site.posts == 0
        assert browser.screenshot()[:2] == b"\xff\xd8"
        # The user presses Submit while Claude does nothing. The page must still work.
        import asyncio

        frame = browser._page.frames[1]
        asyncio.run_coroutine_threadsafe(
            frame.evaluate(
                "() => { setTimeout(() => document.querySelector('form').requestSubmit(), 0) }"
            ),
            browser._loop,
        ).result(5)
        deadline = time.time() + 5
        while not site.posts and time.time() < deadline:
            time.sleep(0.05)
        assert site.posts == 1
    finally:
        browser.close()
