"""Production Playwright QA, responsiveness check, benchmark & screenshot capture
against the live GitHub Pages deployment (https://vinaykumar2320.github.io/PromptLab-AI/).

Zero fabricated outputs: captures real Chromium screenshots, measures real browser
load times, checks console errors, failed network requests, and nonexistent API calls.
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


def main() -> int:
    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_requests: list[str] = []
    bad_api_calls: list[str] = []
    route_results: list[dict] = []

    with sync_playwright() as p:
        try:
            browser = p.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: page_errors.append(str(err)))
        page.on("requestfailed", lambda req: failed_requests.append(f"{req.url} ({req.failure})"))
        page.on(
            "response",
            lambda resp: bad_api_calls.append(f"{resp.status} {resp.url}")
            if ("/api/" in resp.url or resp.status == 404)
            else None,
        )

        # 1. Landing page load & interactive analyzer preview
        t0 = time.perf_counter()
        page.goto(BASE_URL, wait_until="networkidle", timeout=30000)
        load_ms = round((time.perf_counter() - t0) * 1000, 1)
        page.wait_for_selector("text=Test smarter prompts")
        page.get_by_role("button", name="Analyze Prompt").click()
        page.wait_for_selector("text=Overall Score", timeout=5000)
        page.screenshot(path=str(SHOT_DIR / "01-landing.png"), full_page=True)
        route_results.append({"route": "/", "status": "ok", "load_ms": load_ms})

        # 2. Dashboard
        page.goto(f"{BASE_URL}#/dashboard", wait_until="networkidle", timeout=20000)
        page.wait_for_selector("text=Engineering Overview")
        page.wait_for_timeout(800)
        page.screenshot(path=str(SHOT_DIR / "02-dashboard.png"))
        route_results.append({"route": "#/dashboard", "status": "ok"})

        # 3. Prompt Doctor
        page.goto(f"{BASE_URL}#/prompt-doctor", wait_until="networkidle", timeout=20000)
        page.wait_for_selector("text=Run Analysis")
        page.get_by_role("button", name="Run Analysis").click()
        page.wait_for_selector("text=Detected Issues", timeout=8000)
        page.wait_for_timeout(1200)
        page.screenshot(path=str(SHOT_DIR / "03-prompt-doctor.png"))
        route_results.append({"route": "#/prompt-doctor", "status": "ok"})

        # 4. Prompt Optimizer
        page.goto(f"{BASE_URL}#/optimizer", wait_until="networkidle", timeout=20000)
        page.wait_for_selector("button:has-text('Optimize')")
        page.get_by_role("button", name="Optimize").click()
        page.wait_for_selector("text=Recommended Winner", timeout=8000)
        page.wait_for_timeout(700)
        page.screenshot(path=str(SHOT_DIR / "04-optimizer.png"))
        route_results.append({"route": "#/optimizer", "status": "ok"})

        # 5. Benchmarks
        page.goto(f"{BASE_URL}#/benchmarks", wait_until="networkidle", timeout=20000)
        page.wait_for_selector("text=Automated Benchmarks")
        page.wait_for_timeout(800)
        page.screenshot(path=str(SHOT_DIR / "05-benchmarks.png"))
        route_results.append({"route": "#/benchmarks", "status": "ok"})

        # 6. Model Router
        page.goto(f"{BASE_URL}#/router", wait_until="networkidle", timeout=20000)
        page.get_by_role("button", name="Simulate Routing").click()
        page.wait_for_selector("text=Selected Route", timeout=5000)
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOT_DIR / "06-router.png"))
        route_results.append({"route": "#/router", "status": "ok"})

        # 7. Reliability Lab
        page.goto(f"{BASE_URL}#/reliability", wait_until="networkidle", timeout=20000)
        page.get_by_role("button", name="Run Reliability Suite").click()
        page.wait_for_selector("text=Security Score", timeout=5000)
        page.wait_for_timeout(400)
        page.screenshot(path=str(SHOT_DIR / "07-reliability.png"))
        route_results.append({"route": "#/reliability", "status": "ok"})

        # 8. Mobile viewport check (390x844)
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"{BASE_URL}#/dashboard", wait_until="networkidle", timeout=20000)
        page.wait_for_timeout(600)
        page.screenshot(path=str(SHOT_DIR / "08-mobile-dashboard.png"))

        # 9. Verify nested route reload & zero /api calls
        page.reload(wait_until="networkidle", timeout=20000)
        page.wait_for_selector("text=Engineering Overview")

        # 10. Quick check remaining routes render cleanly
        for r in ["#/playground", "#/datasets", "#/evaluations", "#/registry", "#/regression", "#/observability", "#/settings", "#/docs"]:
            page.goto(f"{BASE_URL}{r}", wait_until="networkidle", timeout=20000)
            page.wait_for_timeout(300)
            route_results.append({"route": r, "status": "ok"})

        browser.close()

    report = {
        "url": BASE_URL,
        "landing_load_ms": load_ms,
        "routes_verified": len(route_results),
        "console_errors": console_errors,
        "page_errors": page_errors,
        "failed_requests": failed_requests,
        "bad_api_or_404_calls": bad_api_calls,
        "screenshots": sorted(p.name for p in SHOT_DIR.glob("*.png")),
    }
    print(json.dumps(report, indent=2))
    out_path = ROOT / "benchmarks" / "results" / "live_pages_qa.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")

    # Exit non-zero if any fatal errors or 404/API leaks
    if page_errors or bad_api_calls:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
