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
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
DATA_NORM = ROOT / "data" / "normalized"
LANGS = ["en", "zh-CN", "zh-TW", "ja", "ko"]
BASE_SITE_URL = "https://groku.qiwihui.com"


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
    if total_bytes > 600 * 1024 * 1024:
        errs.append(f"dist/ exceeds 600MB ({total_bytes} bytes)")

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

    if not (DIST / "assets" / "hls.min.js").is_file():
        errs.append("dist/assets/hls.min.js missing")
    for req_file in ("assets/favicon.svg", "favicon.svg", "llms.txt", "llms-full.txt", "robots.txt", "sitemap.xml"):
        if not (DIST / req_file).is_file():
            errs.append(f"dist/{req_file} missing")
    for lang in LANGS:
        for geo_f in (f"{lang}/llms.txt", f"{lang}/llms-full.txt"):
            if not (DIST / geo_f).is_file():
                errs.append(f"dist/{geo_f} missing")

    # Verify XML Sitemap (575 canonical URLs, no /main/ or /dashboard/, valid xhtml:link x-default)
    sitemap_p = DIST / "sitemap.xml"
    if sitemap_p.is_file():
        try:
            sm_root = ET.fromstring(sitemap_p.read_text("utf-8"))
            ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9", "xhtml": "http://www.w3.org/1999/xhtml"}
            url_elems = sm_root.findall("sm:url", ns)
            if len(url_elems) != 575:
                errs.append(f"sitemap.xml expected 575 canonical URLs, got {len(url_elems)}")
            for u_el in url_elems:
                loc_el = u_el.find("sm:loc", ns)
                loc = loc_el.text.strip() if loc_el is not None and loc_el.text else ""
                if not loc.startswith(BASE_SITE_URL):
                    errs.append(f"sitemap bad loc: {loc}")
                    continue
                if "/dashboard/" in loc or "/main/" in loc:
                    errs.append(f"sitemap includes non-canonical URL: {loc}")
                rel = loc[len(BASE_SITE_URL):].lstrip("/")
                if not (DIST / rel / "index.html").is_file():
                    errs.append(f"sitemap loc missing target file: {loc}")
                alts = [a.attrib.get("hreflang") for a in u_el.findall("xhtml:link", ns)]
                if "x-default" not in alts:
                    errs.append(f"sitemap url missing x-default hreflang: {loc}")
        except Exception as exc:
            errs.append(f"sitemap.xml parse error: {exc}")

    for lang in LANGS:
        audio_manifest_p = ROOT / "data" / "audio" / lang / "manifest.json"
        if audio_manifest_p.is_file():
            man = json.loads(audio_manifest_p.read_text("utf-8")).get("items") or {}
            for key, info in man.items():
                cs, ls = key.split("/", 1)
                page_p = (DIST / lang / cs / "index.html") if ls == "main" else (DIST / lang / cs / ls / "index.html")
                if not page_p.is_file():
                    errs.append(f"missing {lang} audio lesson page: {page_p}")
                elif info["path"] not in page_p.read_text("utf-8"):
                    errs.append(f"missing audio link {info['path']} in {page_p.relative_to(DIST)}")

    subs_dir = ROOT / "site_assets" / "subs"
    if subs_dir.is_dir():
        for vf in subs_dir.glob("*.vtt"):
            if not (DIST / "assets" / "subs" / vf.name).is_file():
                errs.append(f"missing dist/assets/subs/{vf.name}")

    html_files = list(DIST.rglob("*.html"))
    for hf in html_files:
        rel_hf = hf.relative_to(DIST).as_posix()
        txt = hf.read_text("utf-8")
        if "<title>" not in txt:
            errs.append(f"{hf}: missing <title>")
        if "synced-caption-bar" in txt:
            errs.append(f"{rel_hf}: legacy synced-caption-bar present")
        if "transcript-box" in txt:
            errs.append(f"{rel_hf}: transcript-box should be hidden/removed")
        if "https://www.googletagmanager.com/gtm.js?id=GTM-KH6SLLNB" not in txt:
            errs.append(f"{rel_hf}: missing Google Tag GTM-KH6SLLNB")

        if rel_hf in ("404.html", "index.html") or rel_hf.endswith("/dashboard/index.html") or rel_hf.endswith("/main/index.html"):
            if "noindex" not in txt:
                errs.append(f"{rel_hf}: missing noindex directive")
        elif any(rel_hf.startswith(f"{lg}/") for lg in LANGS):
            for marker in ('<meta name="description"', '<link rel="canonical"', 'hreflang="x-default"', 'property="og:title"', 'property="og:image"', 'name="twitter:card"'):
                if marker not in txt:
                    errs.append(f"{rel_hf}: missing SEO marker {marker}")
            ld_matches = re.findall(r'<script type="application/ld\+json">(.*?)</script>', txt, flags=re.S)
            if not ld_matches:
                errs.append(f"{rel_hf}: missing JSON-LD")
            else:
                for raw_ld in ld_matches:
                    try:
                        parsed_ld = json.loads(raw_ld.replace("<\\/", "</"))
                        if parsed_ld.get("@context") != "https://schema.org":
                            errs.append(f"{rel_hf}: JSON-LD missing schema.org context")
                    except Exception as exc:
                        errs.append(f"{rel_hf}: invalid JSON-LD ({exc})")
            md_m = re.search(r'<link rel="alternate" type="text/markdown"[^>]*href="([^"]+)"', txt)
            if not md_m:
                errs.append(f"{rel_hf}: missing alternate text/markdown link")
            else:
                md_href = md_m.group(1)
                md_rel = md_href[len(BASE_SITE_URL):].lstrip("/") if md_href.startswith(BASE_SITE_URL) else md_href.lstrip("/")
                if not (DIST / md_rel).is_file():
                    errs.append(f"{rel_hf}: missing markdown twin target {md_rel}")

        for raw_href in re.findall(r'href="(/[^"]*)"', txt):
            href = raw_href.split("#", 1)[0].split("?", 1)[0]
            if not href or href == "/":
                continue
            rel = href.lstrip("/")
            target = DIST / rel
            if href.endswith("/"):
                target = DIST / rel / "index.html"
            if not target.exists():
                errs.append(f"{rel_hf}: broken internal href {raw_href}")
        for src in re.findall(r'src="(/assets/[^"]+)"', txt):
            target = DIST / src.lstrip("/")
            if not target.is_file():
                errs.append(f"{rel_hf}: missing asset {src}")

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
            "/zh-CN/ai-foundations/spotting-hallucinations/",
            "/zh-CN/meet-grok-bot-your-team-of-ai-agents/watch-the-recording/",
            "/zh-CN/grok-bot-best-practices/",
            "/ja/cloud-agents-and-automations-building-a-self-driving-codebase/",
            "/assets/style.css",
            "/assets/app.js",
            "/assets/hls.min.js",
            "/assets/favicon.svg",
            "/favicon.svg",
            "/robots.txt",
            "/sitemap.xml",
            "/llms.txt",
            "/llms-full.txt",
            "/en/llms.txt",
            "/zh-CN/llms.txt",
            "/en/ai-foundations/index.md",
            "/zh-CN/ai-foundations/spotting-hallucinations/index.md",
            "/en/ai-foundations/intro-to-ai-models/",
            "/zh-TW/ai-foundations/spotting-hallucinations/",
            "/ja/ai-foundations/intro-to-ai-models/",
            "/ko/grok-bot-best-practices/",
            "/en/grok-bot-best-practices/",
            "/assets/audio/en/grok-bot-best-practices__main.mp3",
            "/assets/audio/zh-CN/grok-bot-best-practices__main.mp3",
            "/assets/audio/zh-TW/grok-bot-best-practices__main.mp3",
            "/assets/audio/ja/grok-bot-best-practices__main.mp3",
            "/assets/audio/ko/grok-bot-best-practices__main.mp3",
            "/assets/subs/mux-00SK9XD8m5fIm100PWABbCMNLn00geS7EwpcGM7JQW02oaU.en.vtt",
            "/assets/subs/mux-00SK9XD8m5fIm100PWABbCMNLn00geS7EwpcGM7JQW02oaU.zh-CN.vtt",
            "/assets/subs/mux-00SK9XD8m5fIm100PWABbCMNLn00geS7EwpcGM7JQW02oaU.zh-TW.vtt",
            "/assets/subs/mux-00SK9XD8m5fIm100PWABbCMNLn00geS7EwpcGM7JQW02oaU.ja.vtt",
            "/assets/subs/mux-00SK9XD8m5fIm100PWABbCMNLn00geS7EwpcGM7JQW02oaU.ko.vtt",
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
