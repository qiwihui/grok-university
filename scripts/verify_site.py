#!/usr/bin/env python3
"""Verify built static site in dist/ for link integrity, dashboards, overviews, assets, and HTTP 200 responses."""

from __future__ import annotations

import functools
import http.server
import json
import re
import socketserver
import sys
import threading
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
DATA_NORM = ROOT / "data" / "normalized"
LANGS = ["en", "zh-CN", "zh-TW", "ja", "ko"]


def verify_files() -> list[str]:
    errs: list[str] = []
    if not DIST.is_dir():
        return ["dist/ directory does not exist"]

    cname = DIST / "CNAME"
    if not cname.is_file() or cname.read_text("utf-8").strip() != "groku.qiwihui.com":
        errs.append("dist/CNAME missing or incorrect")
    if not (DIST / ".nojekyll").is_file():
        errs.append("dist/.nojekyll missing")
    if not (DIST / "index.html").is_file():
        errs.append("dist/index.html missing")

    total_bytes = sum(p.stat().st_size for p in DIST.rglob("*") if p.is_file())
    if total_bytes > 500 * 1024 * 1024:
        errs.append(f"dist/ exceeds 500MB ({total_bytes} bytes)")

    norm_cat = json.loads((DATA_NORM / "catalog.json").read_text("utf-8"))
    for lang in LANGS:
        if not (DIST / lang / "index.html").is_file():
            errs.append(f"missing catalog page: /{lang}/index.html")
        dash_p = DIST / lang / "dashboard" / "index.html"
        if not dash_p.is_file():
            errs.append(f"missing dashboard page: /{lang}/dashboard/index.html")
        elif 'id="groku-manifest"' not in dash_p.read_text("utf-8"):
            errs.append(f"dashboard missing groku-manifest: /{lang}/dashboard/index.html")

        for it in norm_cat["items"]:
            slug = it["slug"]
            course_p = DIST / lang / slug / "index.html"
            if not course_p.is_file():
                errs.append(f"missing course page: /{lang}/{slug}/index.html")
            elif it["kind"] != "article":
                ctxt = course_p.read_text("utf-8")
                if "course-overview-hero" not in ctxt:
                    errs.append(f"course page missing overview hero: /{lang}/{slug}/index.html")
            for lt in it["lessonTitles"]:
                if lt["access"] == "open":
                    lp = DIST / lang / slug / lt["slug"] / "index.html"
                    if not lp.is_file():
                        errs.append(f"missing lesson page: /{lang}/{slug}/{lt['slug']}/index.html")

    html_files = list(DIST.rglob("*.html"))
    for hf in html_files:
        txt = hf.read_text("utf-8")
        if "<title>" not in txt:
            errs.append(f"{hf}: missing <title>")
        for raw_href in re.findall(r'href="(/[^"]*)"', txt):
            href = raw_href.split("#", 1)[0].split("?", 1)[0]
            if not href or href == "/":
                continue
            rel = href.lstrip("/")
            target = DIST / rel
            if href.endswith("/"):
                target = DIST / rel / "index.html"
            if not target.exists():
                errs.append(f"{hf.relative_to(DIST)}: broken internal href {raw_href}")
        for src in re.findall(r'src="(/assets/[^"]+)"', txt):
            target = DIST / src.lstrip("/")
            if not target.is_file():
                errs.append(f"{hf.relative_to(DIST)}: missing asset {src}")

    return errs


def verify_http() -> list[str]:
    errs: list[str] = []
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DIST))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        routes = [
            "/",
            "/en/",
            "/zh-CN/",
            "/zh-TW/",
            "/ja/",
            "/ko/",
            "/en/dashboard/",
            "/zh-CN/dashboard/",
            "/zh-TW/dashboard/",
            "/ja/dashboard/",
            "/ko/dashboard/",
            "/zh-CN/meet-grok-bot-your-team-of-ai-agents/",
            "/en/meet-grok-bot-your-team-of-ai-agents/",
            "/zh-CN/ai-foundations/",
            "/zh-CN/ai-foundations/intro-to-ai-models/",
            "/zh-CN/grok-bot-best-practices/",
            "/ja/cloud-agents-and-automations-building-a-self-driving-codebase/",
            "/assets/style.css",
            "/assets/app.js",
        ]
        for r in routes:
            url = f"http://127.0.0.1:{port}{r}"
            try:
                with urllib.request.urlopen(url, timeout=5) as resp:
                    if resp.status != 200:
                        errs.append(f"HTTP {resp.status} for {r}")
            except Exception as exc:
                errs.append(f"HTTP check failed for {r}: {exc}")
    finally:
        httpd.shutdown()
        httpd.server_close()
    return errs


def main() -> int:
    errs = verify_files() + verify_http()
    html_count = len(list(DIST.rglob("*.html"))) if DIST.exists() else 0
    size_mb = round(sum(p.stat().st_size for p in DIST.rglob("*") if p.is_file()) / (1024 * 1024), 2) if DIST.exists() else 0
    print(f"Verified {html_count} HTML files ({size_mb} MB). Errors: {len(errs)}")
    for e in errs[:30]:
        print(" -", e)
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
