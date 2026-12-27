"""Capture clean 1440x900 Demo screenshots for Nexus Mods listing (no Steam ID leak)."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "nexus" / "screenshots"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_ready(url: str, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.2)
    raise RuntimeError(f"Server did not become ready at {url}")


def capture_screenshots(out_dir: Path = OUT_DIR) -> list[Path]:
    from playwright.sync_api import sync_playwright

    out_dir.mkdir(parents=True, exist_ok=True)
    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"

    # Strip APPDATA so the server never auto-loads a local Steam save or leaks a Steam ID
    env = dict(os.environ)
    env["APPDATA"] = ""
    with tempfile.TemporaryFile() as log_file:
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "backend.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(ROOT),
            env=env,
            stdout=log_file,
            stderr=subprocess.STDOUT,
        )
        saved: list[Path] = []
        console_errors: list[str] = []
        http_errors: list[str] = []
        try:
            _wait_ready(f"{base_url}/api/meta")
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
                    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                    page.on("response", lambda resp: http_errors.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None)

                    page.goto(base_url, wait_until="networkidle")
                    page.wait_for_selector("#demoSelect option[value='midgame']", state="attached")
                    with page.expect_response(lambda r: r.url.endswith("/api/optimize") and r.status == 200, timeout=20000):
                        page.select_option("#demoSelect", "midgame")
                    page.wait_for_selector("#topBuildsList .build-card", timeout=20000)

                    status = page.locator("#saveStatus").inner_text()
                    assert "Demo" in status and "Save loaded" not in status, f"Expected Demo status, got {status!r}"
                    # Dismiss toast if visible so screenshots stay crisp
                    page.evaluate("const t = document.getElementById('toast'); if (t) t.classList.add('hidden');")
                    page.wait_for_timeout(300)

                    p1 = out_dir / "01-top5-results.png"
                    page.screenshot(path=str(p1), full_page=False)
                    saved.append(p1)

                    page.click('.tab[data-tab="upgrades"]')
                    page.wait_for_function(
                        "(() => { const t = document.getElementById('upgradesContent').innerText.trim(); return t.length > 0 && !t.includes('Open this tab after loading') && !t.includes('Analyzing worthwhile upgrade parts'); })()",
                        timeout=30000,
                    )
                    page.wait_for_timeout(300)
                    p2 = out_dir / "02-worthwhile-upgrades.png"
                    page.screenshot(path=str(p2), full_page=False)
                    saved.append(p2)

                    page.click('.tab[data-tab="results"]')
                    with page.expect_response(lambda r: r.url.endswith("/api/optimize") and r.status == 200, timeout=20000):
                        page.click("#btnModeArena")
                    page.wait_for_function(
                        "document.getElementById('missionBriefCard').innerText.includes('29/F')",
                        timeout=20000,
                    )
                    page.wait_for_selector("#topBuildsList .build-card", timeout=20000)
                    page.wait_for_timeout(200)
                    p3 = out_dir / "03-arena-brief.png"
                    page.screenshot(path=str(p3), full_page=False)
                    saved.append(p3)

                    page.click('.tab[data-tab="inventory"]')
                    page.wait_for_timeout(250)
                    p4 = out_dir / "04-owned-parts.png"
                    page.screenshot(path=str(p4), full_page=False)
                    saved.append(p4)

                    assert not http_errors, f"HTTP errors >= 400: {http_errors}"
                    assert not console_errors, f"Console errors: {console_errors}"
                finally:
                    browser.close()
        except Exception as exc:
            log_file.seek(0)
            tail = log_file.read().decode("utf-8", errors="replace")[-2000:]
            raise RuntimeError(f"{exc}\n--- server log ---\n{tail}") from exc
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
        return saved


if __name__ == "__main__":
    paths = capture_screenshots()
    for p in paths:
        print(f"Captured {p} ({p.stat().st_size / 1024:.1f} KB)")
