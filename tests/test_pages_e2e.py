"""Playwright E2E smoke test for the static GitHub Pages Pyodide bundle (dist/).

Serves dist/ under /ac6-optimizer/ to catch subpath bugs and tests Pyodide boot,
Demo Chapter 1, Optimize, Upgrades, Arena mode, and client-side encrypted .sl2 upload.
"""

from __future__ import annotations

import functools
import hashlib
import http.server
import socket
import struct
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from scripts.build_pages import build_pages  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _make_synthetic_sl2(path: Path) -> None:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    from backend.save_parser import CHECKSUM_TAIL, SL2_AES_KEY

    def sec(name: str, payload: bytes) -> bytes:
        return name.encode("ascii").ljust(16, b"\x00") + struct.pack("<IIII", len(payload), 0, 0, 0) + payload

    eq = bytearray(0x2E0)
    struct.pack_into("<I", eq, 0xF0, 10010100)  # R-Arm: RF-024 TURNER
    struct.pack_into("<I", eq, 0x134, 50000000)  # Head: HD-011 MELANDER
    struct.pack_into("<I", eq, 0x138, 51000000)  # Core: BD-011 MELANDER
    struct.pack_into("<I", eq, 0x13C, 52000000)  # Arms: AR-011 MELANDER
    struct.pack_into("<I", eq, 0x140, 53000000)  # Legs: LG-011 MELANDER
    struct.pack_into("<I", eq, 0x148, 60070400)  # Booster: BST-G1/P10
    struct.pack_into("<I", eq, 0x14C, 65000000)  # Generator: AG-J-098 JOSO
    struct.pack_into("<I", eq, 0x150, 70000000)  # FCS: FCS-G1/P01
    struct.pack_into("<IIII", eq, 0x290, 0x08000001, 10010100, 1, 1)
    struct.pack_into("<IIII", eq, 0x2A0, 0x18000002, 0x10000000 | 50000000, 1, 2)
    struct.pack_into("<IIII", eq, 0x2B0, 0x58000003, 0x50000000 | 65000000, 1, 3)
    struct.pack_into("<IIII", eq, 0x2C0, 0x68000004, 0x60000000 | 60070400, 1, 4)
    struct.pack_into("<IIII", eq, 0x2D0, 0x78000005, 0x70000000 | 70000000, 1, 5)

    gdm_payload = sec("EquipData", bytes(eq)) + sec("OsReinforce", b"\x01" + b"\x00" * 79)
    pt = bytearray(b"\x00\x00\x00\x00" + sec("GameDataMan", gdm_payload))
    pad = (-len(pt) - CHECKSUM_TAIL) % 16
    pt.extend(b"\x00" * pad)
    md5 = hashlib.md5(pt[4:]).digest()
    pt.extend(md5 + b"\x00" * 0x0C)
    iv = b"\x03" * 16
    enc = Cipher(algorithms.AES(SL2_AES_KEY), modes.CBC(iv)).encryptor()
    blob = iv + enc.update(bytes(pt)) + enc.finalize()
    hdr = bytearray(0x60)
    hdr[:4] = b"BND4"
    struct.pack_into("<i", hdr, 0x0C, 1)
    struct.pack_into("<qI", hdr, 0x48, len(blob), 0x60)
    path.write_bytes(bytes(hdr) + blob)


class _SubpathHandler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self, path: str) -> str:
        prefix = "/ac6-optimizer/"
        if path == "/ac6-optimizer":
            return str(Path(self.directory) / "__missing__")
        if not path.startswith(prefix):
            return str(Path(self.directory) / "__missing__")
        rel = path[len(prefix):]
        return super().translate_path("/" + rel)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass


def run_pages_e2e() -> None:
    from playwright.sync_api import sync_playwright

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        dist = build_pages(tmp_path / "dist")
        sl2_path = tmp_path / "synth_pages.sl2"
        _make_synthetic_sl2(sl2_path)

        port = _free_port()
        handler = functools.partial(_SubpathHandler, directory=str(dist))
        server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base_url = f"http://127.0.0.1:{port}/ac6-optimizer/"

        console_errors: list[str] = []
        http_errors: list[str] = []
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                try:
                    page = browser.new_page(viewport={"width": 1440, "height": 900})
                    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                    page.on("response", lambda resp: http_errors.append(f"{resp.status} {resp.url}") if resp.status >= 400 else None)

                    page.goto(base_url, wait_until="domcontentloaded")
                    # Wait for Pyodide worker + Demo Chapter 1 load
                    page.wait_for_function(
                        "Number(document.getElementById('invCountBadge').textContent) > 0",
                        timeout=90000,
                    )
                    init_status = page.locator("#saveStatus").inner_text()
                    assert "Engine error" not in init_status and "Initialization error" not in init_status, init_status
                    page.wait_for_selector("#topBuildsList .build-card", timeout=30000)

                    # Re-run optimize
                    page.click("#btnOptimize")
                    page.wait_for_selector("#topBuildsList .build-card", timeout=30000)

                    # Switch to Upgrades tab and verify non-placeholder output
                    page.click('.tab[data-tab="upgrades"]')
                    page.wait_for_function(
                        "document.getElementById('upgradesContent').innerText.trim().length > 0 && !document.getElementById('upgradesContent').innerText.includes('Open this tab after loading')",
                        timeout=60000,
                    )

                    # Arena mode + back to Campaign
                    page.click('.tab[data-tab="results"]')
                    page.click("#btnModeArena")
                    page.wait_for_function(
                        "document.getElementById('missionBriefCard').innerText.includes('29/F')",
                        timeout=30000,
                    )
                    page.click("#btnModeCampaign")
                    page.wait_for_selector("#topBuildsList .build-card", timeout=30000)

                    # Upload synthetic encrypted .sl2 and verify client-side Web Crypto decryption + MD5 OK
                    page.set_input_files("#fileUpload", str(sl2_path))
                    page.wait_for_function(
                        "document.getElementById('saveStatus').innerText.includes('Save loaded')",
                        timeout=30000,
                    )
                    status_text = page.locator("#saveStatus").inner_text()
                    assert "MD5 OK" in status_text, f"Expected MD5 OK in save status, got: {status_text!r}"
                    inv_meta = page.locator("#invMetaText").inner_text()
                    assert "synth_pages.sl2" in inv_meta, f"Expected filename in #invMetaText, got: {inv_meta!r}"
                    status_cls = page.locator("#saveStatus").get_attribute("class") or ""
                    assert "warn" not in status_cls, f"Expected ok status pill, got class={status_cls!r} text={status_text!r}"

                    assert not http_errors, f"HTTP errors >= 400: {http_errors}"
                    assert not console_errors, f"Console errors: {console_errors}"
                finally:
                    browser.close()
        finally:
            server.shutdown()
            server.server_close()

    print("Pages E2E smoke test PASSED (Pyodide + subpath + demo + optimize + upgrades + arena + encrypted .sl2)")


if __name__ == "__main__":
    run_pages_e2e()
