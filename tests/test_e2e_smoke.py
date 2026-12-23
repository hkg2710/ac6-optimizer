"""Playwright E2E smoke test for the AC6 Build Optimizer web UI (T-01).

Run manually after installing dev deps:
    pip install -r requirements-dev.txt
    python -m playwright install chromium
    python tests/test_e2e_smoke.py
"""

from __future__ import annotations

import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(url: str, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return
        except Exception as exc:  # pragma: no cover - polling startup
            last_err = exc
            time.sleep(0.2)
    raise RuntimeError(f"Server did not become ready at {url}: {last_err}")


def run_smoke() -> None:
    from playwright.sync_api import sync_playwright

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    log_file = tempfile.TemporaryFile()
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(ROOT),
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )
    try:
        try:
            _wait_ready(f"{base_url}/api/meta")
        except RuntimeError as exc:
            log_file.seek(0)
            out = log_file.read().decode("utf-8", errors="replace")[-2000:]
            raise RuntimeError(f"{exc}\nServer log:\n{out}") from exc
        console_errors: list[str] = []
        http_errors: list[str] = []

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                page.on("response", lambda resp: http_errors.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None)

                resp = page.goto(base_url, wait_until="networkidle")
                assert resp is not None and resp.headers.get("cache-control") == "no-cache", f"Expected Cache-Control: no-cache on /, got {resp.headers if resp else None}"
                page.wait_for_selector("#demoSelect option[value='chapter1']", state="attached")
                # Catch swallowed init() errors (rendered into #saveStatus without emitting console.error)
                init_status = page.locator("#saveStatus").inner_text()
                assert "Initialization error" not in init_status, f"UI init failed: {init_status}"

                # Select Demo Chapter 1 and verify owned parts + Top 5 build cards render
                page.select_option("#demoSelect", "chapter1")
                page.wait_for_function("Number(document.getElementById('invCountBadge').textContent) > 0")
                page.wait_for_selector("#topBuildsList .build-card", timeout=20000)

                # Explicit Optimize click re-runs cleanly
                with page.expect_response(lambda r: r.url.endswith("/api/optimize") and r.status == 200, timeout=20000):
                    page.click("#btnOptimize")
                page.wait_for_selector("#topBuildsList .build-card", timeout=20000)
                cards = page.locator("#topBuildsList .build-card").count()
                assert cards >= 1, f"Expected >= 1 build card, got {cards}"

                # Switch to Upgrades tab and wait for content to update
                page.click('.tab[data-tab="upgrades"]')
                page.wait_for_function(
                    "document.getElementById('upgradesContent').innerText.trim().length > 0 && !document.getElementById('upgradesContent').innerText.includes('Open this tab after loading')",
                    timeout=30000,
                )

                # Switch back to Results tab and exercise Arena Mode + Arena Brief Card
                page.click('.tab[data-tab="results"]')
                with page.expect_response(lambda r: r.url.endswith("/api/optimize") and r.status == 200, timeout=20000):
                    page.click("#btnModeArena")
                page.wait_for_function(
                    "document.getElementById('missionBriefCard').innerText.includes('29/F')",
                    timeout=20000,
                )
                page.wait_for_selector("#topBuildsList .build-card", timeout=20000)
                with page.expect_response(lambda r: r.url.endswith("/api/optimize") and r.status == 200, timeout=20000):
                    page.click("#btnModeCampaign")
                page.wait_for_selector("#topBuildsList .build-card", timeout=20000)

                assert not http_errors, f"HTTP errors >= 400: {http_errors}"
                assert not console_errors, f"Console errors: {console_errors}"
            finally:
                browser.close()
        print("E2E smoke test PASSED (0 console errors, 0 HTTP >= 400)")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        log_file.close()


if __name__ == "__main__":
    run_smoke()
