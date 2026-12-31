"""Cross-browser Playwright QA across Chromium (Chrome), Firefox, and WebKit
against https://vinaykumar2320.github.io/PromptLab-AI/.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = "https://vinaykumar2320.github.io/PromptLab-AI/"
ROOT = Path(__file__).resolve().parents[1]


def run_browser(p, name: str) -> dict:
    console_errors: list[str] = []
    page_errors: list[str] = []
    bad_requests: list[str] = []
    t0 = time.perf_counter()

    if name == "chromium":
        browser = p.chromium.launch(channel="chrome", headless=True)
    elif name == "firefox":
        browser = p.firefox.launch(headless=True)
    else:
        browser = p.webkit.launch(headless=True)

    page = browser.new_page(viewport={"width": 1280, "height": 800})
    page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
    page.on("pageerror", lambda err: page_errors.append(str(err)))
    page.on("response", lambda resp: bad_requests.append(f"{resp.status} {resp.url}") if resp.status == 404 or "/api/" in resp.url else None)

    page.goto(BASE_URL, wait_until="networkidle", timeout=30000)
    load_ms = round((time.perf_counter() - t0) * 1000, 1)
    page.wait_for_selector("text=Test smarter prompts")
    page.get_by_role("button", name="Analyze Prompt").click()
    page.wait_for_selector("text=Overall Score", timeout=6000)

    # Verify nested routes, mode selector, and standalone computation
    for route, marker in [
        ("#/dashboard", "Engineering Overview"),
        ("#/evaluations", "Evaluation Engine"),
        ("#/router", "Intelligent Model Router"),
        ("#/reliability", "Reliability & Security Lab"),
        ("#/settings", "Settings & Runtime Configuration"),
    ]:
        page.goto(f"{BASE_URL}{route}", wait_until="networkidle", timeout=20000)
        page.wait_for_selector(f"text={marker}", timeout=8000)

    # Verify execution mode selector exists in header
    has_mode_selector = page.locator("select[aria-label='Execution mode selector']").count() == 1

    browser.close()
    return {
        "browser": name,
        "passed": len(page_errors) == 0 and len(bad_requests) == 0,
        "landing_load_ms": load_ms,
        "has_mode_selector": has_mode_selector,
        "console_errors": console_errors,
        "page_errors": page_errors,
        "bad_requests": bad_requests,
    }


def main() -> int:
    results = []
    with sync_playwright() as p:
        for b in ("chromium", "firefox", "webkit"):
            try:
                results.append(run_browser(p, b))
            except Exception as exc:
                results.append({"browser": b, "passed": False, "error": str(exc)})

    out = ROOT / "benchmarks" / "results" / "cross_browser_qa.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    return 0 if all(r.get("passed") for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
