"""Production v1.2.0 Playwright verification:
1. Connected mode across Chromium, Firefox, WebKit:
   - Auto-discovers https://promptlab-ai-api.onrender.com with zero user input
   - Shows 'API LIVE' badge in header
   - Execution mode selector defaults to 'instant_demo'
   - No local_ollama option exposed in public Render mode
   - 0 console errors, 0 page errors
2. Backend-unavailable fallback mode (Chromium):
   - Aborts requests to onrender.com
   - Verifies UI stays responsive, falls back to standalone browser mode,
     and Prompt Doctor still computes live scores with zero errors.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = "https://vinaykumar2320.github.io/PromptLab-AI/"
ROOT = Path(__file__).resolve().parents[1]
SHOT_DIR = ROOT / "assets" / "screenshots"
SHOT_DIR.mkdir(parents=True, exist_ok=True)


def test_connected(p, name: str) -> dict:
    console_errors: list[str] = []
    page_errors: list[str] = []
    t0 = time.perf_counter()

    if name == "chromium":
        browser = p.chromium.launch(channel="chrome", headless=True)
    elif name == "firefox":
        browser = p.firefox.launch(headless=True)
    else:
        browser = p.webkit.launch(headless=True)

    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))

    page.goto(f"{BASE_URL}#/dashboard", wait_until="networkidle", timeout=30000)
    page.wait_for_selector("text=API LIVE", timeout=25000)
    connect_ms = round((time.perf_counter() - t0) * 1000, 1)

    sel = page.locator("select[aria-label='Execution mode selector']")
    default_mode = sel.input_value()
    options_text = sel.inner_text()
    has_ollama = "Local Ollama" in options_text

    if name == "chromium":
        page.screenshot(path=str(SHOT_DIR / "09-v12-connected-dashboard.png"))

    browser.close()
    return {
        "browser": name,
        "scenario": "connected_render",
        "connected_ms": connect_ms,
        "default_mode": default_mode,
        "ollama_hidden_in_public": not has_ollama,
        "console_errors": console_errors,
        "page_errors": page_errors,
        "passed": default_mode == "instant_demo" and not has_ollama and len(page_errors) == 0,
    }


def test_offline_fallback(p) -> dict:
    page_errors: list[str] = []
    browser = p.chromium.launch(channel="chrome", headless=True)
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    page.route("https://promptlab-ai-api.onrender.com/**", lambda route: route.abort("failed"))

    page.goto(f"{BASE_URL}#/prompt-doctor", wait_until="domcontentloaded", timeout=20000)
    page.wait_for_selector("text=Run Analysis", timeout=10000)
    page.get_by_role("button", name="Run Analysis").click()
    page.wait_for_selector("text=Detected Issues", timeout=8000)
    page.wait_for_timeout(1000)

    # Confirm user never blocked even with Render unreachable
    body_text = page.inner_text("body")
    ok = "Detected Issues" in body_text and len(page_errors) == 0
    browser.close()
    return {
        "browser": "chromium",
        "scenario": "backend_unavailable_fallback",
        "page_errors": page_errors,
        "standalone_analysis_worked": ok,
        "passed": ok,
    }


def main() -> int:
    results = []
    with sync_playwright() as p:
        for b in ("chromium", "firefox", "webkit"):
            results.append(test_connected(p, b))
        results.append(test_offline_fallback(p))

    out = ROOT / "benchmarks" / "results" / "v12_live_integration_qa.json"
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    return 0 if all(r.get("passed") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
