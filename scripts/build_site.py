#!/usr/bin/env python3
"""Static site generator for Grok University multilingual archive."""

from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_NORM = ROOT / "data" / "normalized"
DATA_TRANS = ROOT / "data" / "translations"
ASSETS_SRC = ROOT / "site_assets"
DIST = ROOT / "dist"

DOMAIN = "groku.qiwihui.com"
BASE_SITE_URL = f"https://{DOMAIN}"
LANGS = [
    ("en", "English"),
    ("zh-CN", "简体中文"),
    ("zh-TW", "繁體中文"),
    ("ja", "日本語"),
    ("ko", "한국어"),
]
STARTER_SLUGS = {
    "ai-foundations",
    "introduction-to-grok-bot",
    "getting-started-with-grok-build",
}


def e(val: str) -> str:
    return html.escape(val or "", quote=True)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def render_topbar(
    lang: str,
    ui: dict,
    rest_path: str,
    breadcrumb: str = "",
    show_menu_btn: bool = False,
    active_nav: str = "",
) -> str:
    options = []
    for code, label in LANGS:
        sel = " selected" if code == lang else ""
        options.append(f'<option value="{e(code)}"{sel}>{e(label)}</option>')

    menu_btn = (
        f'<button type="button" class="btn-ghost mobile-menu-btn" data-menu-toggle aria-label="{e(ui["syllabus"])}">☰</button>'
        if show_menu_btn
        else ""
    )
    crumb_html = f'<span class="crumb-sep">/</span><span class="crumb-title">{e(breadcrumb)}</span>' if breadcrumb else ""
    cat_cls = "top-nav-link active" if active_nav == "catalog" else "top-nav-link"
    dash_cls = "top-nav-link active" if active_nav == "dashboard" else "top-nav-link"

    return f"""<header class="topbar">
  <div class="topbar-inner">
    <div class="topbar-left">
      {menu_btn}
      <a class="brand" href="/{e(lang)}/">
        <span class="brand-mark">G</span>
        <span>{e(ui["siteTitle"])}</span>
      </a>
      <nav class="top-nav" aria-label="Main navigation">
        <a class="{cat_cls}" href="/{e(lang)}/">{e(ui["navCatalog"])}</a>
        <a class="{dash_cls}" href="/{e(lang)}/dashboard/">{e(ui["navDashboard"])}</a>
      </nav>
      {crumb_html}
    </div>
    <div class="topbar-right">
      <select id="lang-select" class="lang-select" data-rest="{e(rest_path)}" aria-label="{e(ui["languageLabel"])}">
        {"".join(options)}
      </select>
      <button type="button" class="btn-ghost" data-theme-toggle aria-label="{e(ui["themeToggle"])}">◐</button>
    </div>
  </div>
</header>"""


def render_shell(
    lang: str,
    title: str,
    desc: str,
    ui: dict,
    topbar_html: str,
    body_html: str,
    canonical_path: str,
    extra_scripts: str = "",
) -> str:
    hreflangs = "\n  ".join(
        f'<link rel="alternate" hreflang="{e(code)}" href="{BASE_SITE_URL}/{e(code)}{e(canonical_path)}" />'
        for code, _ in LANGS
    )
    return f"""<!DOCTYPE html>
<html lang="{e(lang)}">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{e(title)}</title>
  <meta name="description" content="{e(desc)}" />
  <link rel="canonical" href="{BASE_SITE_URL}/{e(lang)}{e(canonical_path)}" />
  {hreflangs}
  <link rel="stylesheet" href="/assets/style.css" />
  <script>
    (function(){{
      var t = localStorage.getItem("groku-theme");
      if (t === "dark" || (!t && window.matchMedia("(prefers-color-scheme: dark)").matches)) {{
        document.documentElement.setAttribute("data-theme", "dark");
      }}
    }})();
  </script>
</head>
<body data-copy-label="{e(ui.get("copyCode", "Copy"))}" data-copied-label="{e(ui.get("copiedCode", "Copied"))}">
  {topbar_html}
  {body_html}
  <footer class="site-footer">
    <p>{e(ui["footerAttribution"])} · <a href="https://learn.grok.com/catalog" target="_blank" rel="noopener noreferrer">learn.grok.com/catalog</a></p>
  </footer>
  {extra_scripts}
  <script src="/assets/app.js"></script>
</body>
</html>
"""


def has_synced_sub(sub_key: str, lang: str) -> bool:
    subs_dir = ASSETS_SRC / "subs"
    return (subs_dir / f"{sub_key}.{lang}.json").is_file() and (subs_dir / f"{sub_key}.{lang}.vtt").is_file()


def render_audio_card(audio_entry: dict | None, ui: dict) -> str:
    if not audio_entry:
        return ""
    dur_min = max(1, round(float(audio_entry.get("durationSeconds") or 0) / 60))
    rates = ["0.8", "1", "1.25", "1.5", "2"]
    rate_btns = "".join(
        f'<button type="button" class="speed-pill{" active" if r == "1" else ""}" data-rate="{r}">{r}x</button>'
        for r in rates
    )
    return f"""<section class="audio-listen-card">
  <div class="audio-listen-head">
    <div class="audio-listen-title">
      <span>🎧 {e(ui["audioListenTitle"])}</span>
      <span class="badge">{dur_min} {e(ui["durationMinutes"])}</span>
    </div>
    <div class="audio-speed-group">{rate_btns}</div>
  </div>
  <audio controls preload="metadata" src="{e(audio_entry["path"])}"></audio>
</section>"""


def render_synced_video_player(
    provider: str,
    vid: str,
    lang: str,
    fallback_iframe: str = "",
    title: str = "Video",
) -> str:
    sub_key = f"{provider}-{vid}"
    if provider == "mux":
        hls_src = f"https://stream.mux.com/{vid}.m3u8"
        poster_attr = f' poster="https://image.mux.com/{e(vid)}/thumbnail.jpg"'
        if not fallback_iframe:
            fallback_iframe = f"https://player.mux.com/{vid}?accent-color=%23EB5600"
    else:
        hls_src = f"https://fast.wistia.net/embed/medias/{vid}.m3u8"
        poster_attr = ""
        if not fallback_iframe:
            fallback_iframe = f"https://fast.wistia.net/embed/iframe/{vid}"

    subs_dir = ASSETS_SRC / "subs"
    ordered_langs = [x for x in LANGS if x[0] == lang] + [x for x in LANGS if x[0] != lang]
    tracks: list[str] = []
    for code, label in ordered_langs:
        if (subs_dir / f"{sub_key}.{code}.vtt").is_file():
            default_attr = " default" if code == lang else ""
            tracks.append(
                f'      <track kind="subtitles" srclang="{e(code)}" label="{e(label)}" src="/assets/subs/{e(sub_key)}.{e(code)}.vtt"{default_attr} />'
            )

    tracks_html = "\n".join(tracks)
    return f"""<div class="synced-player" data-provider="{e(provider)}" data-video-id="{e(vid)}" data-sub-key="{e(sub_key)}" data-lang="{e(lang)}" data-hls-src="{e(hls_src)}" data-fallback-iframe="{e(fallback_iframe)}">
  <div class="video-frame">
    <video class="synced-video" controls playsinline crossorigin="anonymous" preload="metadata" title="{e(title)}"{poster_attr}>
{tracks_html}
    </video>
  </div>
</div>"""


def render_synced_transcript_box(sub_key: str, lang: str, ui: dict) -> str:
    toggle_btn = (
        f'<button type="button" class="btn-ghost" data-toggle-en data-show-label="{e(ui["showEnglishTranscript"])}" data-hide-label="{e(ui["hideEnglishTranscript"])}">{e(ui["showEnglishTranscript"])}</button>'
        if lang != "en"
        else ""
    )
    return f"""<section class="transcript-box" data-sync-for="{e(sub_key)}">
  <div class="transcript-header">
    <h3>{e(ui["syncedTranscriptHeading"])} <span data-cue-count></span></h3>
    <div class="transcript-controls">
      {toggle_btn}
      <button type="button" class="pill active" data-toggle-autoscroll>{e(ui["autoScroll"])}</button>
      <a class="btn-ghost" href="/assets/subs/{e(sub_key)}.{e(lang)}.vtt" download>{e(ui["downloadVtt"])}</a>
    </div>
  </div>
  <div class="transcript-list"></div>
</section>"""


def upgrade_mux_embeds(body_html: str, lang: str) -> str:
    def _repl(match: re.Match) -> str:
        mux_id = match.group(1)
        if has_synced_sub(f"mux-{mux_id}", lang):
            return render_synced_video_player("mux", mux_id, lang)
        return match.group(0)

    # Replace <figure ...><iframe src="https://player.mux.com/<id>..." ...></iframe></figure>
    updated = re.sub(
        r'<figure[^>]*>\s*<iframe[^>]+src="https://player\.mux\.com/([A-Za-z0-9_-]+)[^"]*"[^>]*></iframe>\s*</figure>',
        _repl,
        body_html,
        flags=re.I | re.S,
    )
    # Fallback for standalone <iframe> without wrapping <figure>
    updated = re.sub(
        r'<iframe[^>]+src="https://player\.mux\.com/([A-Za-z0-9_-]+)[^"]*"[^>]*></iframe>',
        _repl,
        updated,
        flags=re.I | re.S,
    )
    return updated


def render_video_blocks(
    videos: list[dict],
    en_videos: list[dict],
    ui: dict,
    lang: str = "en",
    skip_mux_iframe: bool = False,
) -> tuple[str, str]:
    """Return (embed_html, transcript_html)."""
    embeds: list[str] = []
    transcripts: list[str] = []

    for idx, v in enumerate(videos):
        provider = v.get("provider")
        vid = v.get("id") or ""
        embed_url = v.get("embedUrl") or ""
        sub_key = f"{provider}-{vid}" if provider in ("mux", "wistia") and vid else ""
        use_synced = bool(sub_key) and has_synced_sub(sub_key, lang)

        if provider == "wistia" and embed_url:
            dur_min = round((v.get("durationSeconds") or 0) / 60)
            dur_badge = f'<p class="article-meta"><span class="badge">{dur_min} {e(ui["durationMinutes"])}</span></p>' if dur_min > 0 else ""
            if use_synced:
                embeds.append(
                    dur_badge
                    + render_synced_video_player(
                        "wistia",
                        vid,
                        lang,
                        fallback_iframe=embed_url,
                        title=v.get("title") or "Video",
                    )
                )
            else:
                embeds.append(
                    f'{dur_badge}<div class="video-frame"><iframe src="{e(embed_url)}" title="{e(v.get("title") or "Video")}" allow="autoplay; fullscreen; picture-in-picture" allowfullscreen loading="lazy"></iframe></div>'
                )
        elif provider == "mux" and embed_url and not skip_mux_iframe:
            if use_synced:
                embeds.append(render_synced_video_player("mux", vid, lang, fallback_iframe=embed_url))
            else:
                embeds.append(
                    f'<div class="video-frame"><iframe src="{e(embed_url)}" title="Video" allow="accelerometer; gyroscope; autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen loading="lazy"></iframe></div>'
                )

        if use_synced:
            transcripts.append(render_synced_transcript_box(sub_key, lang, ui))
            continue

        t_rows = v.get("transcript") or []
        if t_rows:
            en_rows = (en_videos[idx].get("transcript") or []) if idx < len(en_videos) else []
            rows_html = []
            for j, row in enumerate(t_rows):
                en_txt = en_rows[j]["text"] if j < len(en_rows) else ""
                en_div = f'<div class="transcript-en">{e(en_txt)}</div>' if en_txt and en_txt != row.get("text") else ""
                rows_html.append(
                    f'<div class="transcript-row"><div class="transcript-ts">{e(row.get("start", ""))}</div><div><div>{e(row.get("text", ""))}</div>{en_div}</div></div>'
                )
            toggle_btn = (
                f'<button type="button" class="btn-ghost" data-toggle-en data-show-label="{e(ui["showEnglishTranscript"])}" data-hide-label="{e(ui["hideEnglishTranscript"])}">{e(ui["showEnglishTranscript"])}</button>'
                if any(en_rows) and any(en_rows[j]["text"] != t_rows[j]["text"] for j in range(min(len(en_rows), len(t_rows))))
                else ""
            )
            transcripts.append(
                f"""<section class="transcript-box">
  <div class="transcript-header">
    <h3>{e(ui["transcriptHeading"])} ({len(t_rows)})</h3>
    {toggle_btn}
  </div>
  <div class="transcript-list">
    {"".join(rows_html)}
  </div>
</section>"""
            )

    return "\n".join(embeds), "\n".join(transcripts)


def rewrite_source_links(raw_html: str, lang: str) -> str:
    return re.sub(
        r'href="(?:https://learn\.grok\.com)?/(?:courses|learn/article)/([a-z0-9-]+)/?"',
        rf'href="/{lang}/\1/"',
        raw_html,
    )


def main() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True, exist_ok=True)

    # Copy static assets
    dist_assets = DIST / "assets"
    dist_assets.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ASSETS_SRC / "style.css", dist_assets / "style.css")
    shutil.copy2(ASSETS_SRC / "app.js", dist_assets / "app.js")
    if (ASSETS_SRC / "hls.min.js").is_file():
        shutil.copy2(ASSETS_SRC / "hls.min.js", dist_assets / "hls.min.js")
    for folder in ("img", "audio", "subs"):
        if (ASSETS_SRC / folder).exists():
            shutil.copytree(ASSETS_SRC / folder, dist_assets / folder)

    audio_items_by_lang = {}
    for code, _ in LANGS:
        man_p = ROOT / "data" / "audio" / code / "manifest.json"
        audio_items_by_lang[code] = load_json(man_p).get("items", {}) if man_p.is_file() else {}

    # Root files for GitHub Pages
    (DIST / "CNAME").write_text(f"{DOMAIN}\n", encoding="utf-8")
    (DIST / ".nojekyll").write_text("", encoding="utf-8")
    (DIST / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {BASE_SITE_URL}/sitemap.xml\n",
        encoding="utf-8",
    )

    norm_cat = load_json(DATA_NORM / "catalog.json")
    items = norm_cat["items"]
    items_detail = {it["slug"]: load_json(DATA_NORM / "items" / f"{it['slug']}.json") for it in items}

    # Preload UI & translations
    ui_by_lang = {code: load_json(DATA_TRANS / code / "ui.json") for code, _ in LANGS}
    cat_by_lang = {
        code: (load_json(DATA_TRANS / code / "catalog.json")["items"] if code != "en" else {})
        for code, _ in LANGS
    }

    sitemap_urls: list[str] = [f"{BASE_SITE_URL}/"]

    # Root index.html with language detection + static links
    lang_links = " ".join(f'<a class="btn-ghost" href="/{e(c)}/">{e(lbl)}</a>' for c, lbl in LANGS)
    (DIST / "index.html").write_text(
        f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Grok University — Multilingual Archive</title>
  <link rel="stylesheet" href="/assets/style.css" />
  <script>
    (function(){{
      var saved = localStorage.getItem("groku-lang");
      var supported = ["en","zh-CN","zh-TW","ja","ko"];
      if (saved && supported.indexOf(saved) !== -1) {{
        window.location.replace("/" + saved + "/");
        return;
      }}
      var nav = (navigator.language || "en").toLowerCase();
      var target = "en";
      if (nav.indexOf("zh-tw") === 0 || nav.indexOf("zh-hk") === 0 || nav.indexOf("zh-hant") !== -1) target = "zh-TW";
      else if (nav.indexOf("zh") === 0) target = "zh-CN";
      else if (nav.indexOf("ja") === 0) target = "ja";
      else if (nav.indexOf("ko") === 0) target = "ko";
      window.location.replace("/" + target + "/");
    }})();
  </script>
</head>
<body>
  <main class="catalog-wrap" style="text-align:center;padding-top:96px">
    <h1>Grok University</h1>
    <p style="color:var(--text-muted);margin-bottom:24px">Select your preferred language:</p>
    <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap">{lang_links}</div>
  </main>
</body>
</html>
""",
        encoding="utf-8",
    )

    # 404.html
    (DIST / "404.html").write_text(
        render_shell(
            "en",
            "404 — Grok University",
            "Page not found",
            ui_by_lang["en"],
            render_topbar("en", ui_by_lang["en"], "/"),
            '<main class="catalog-wrap" style="text-align:center;padding:96px 20px"><h1>404</h1><p style="color:var(--text-muted)">Page not found.</p><a class="cta-btn" href="/en/">Back to Catalog</a></main>',
            "/",
        ),
        encoding="utf-8",
    )

    def get_item_trans(lang: str, it: dict) -> tuple[str, str, dict[str, str]]:
        if lang == "en":
            return it["title"], it["description"], {lt["slug"]: lt["title"] for lt in it["lessonTitles"]}
        t = cat_by_lang[lang][it["slug"]]
        return t["title"], t["description"], t.get("lessonTitles") or {}

    def load_overview(lang: str, slug: str) -> tuple[list[str], list[dict]]:
        norm_ov_p = DATA_NORM / "overviews" / f"{slug}.json"
        if not norm_ov_p.is_file():
            return items_detail[slug].get("tags") or [], []
        if lang == "en":
            ov = load_json(norm_ov_p)
        else:
            tr_ov_p = DATA_TRANS / lang / "overviews" / f"{slug}.json"
            ov = load_json(tr_ov_p) if tr_ov_p.is_file() else load_json(norm_ov_p)
        tabs = []
        for t in ov.get("tabs") or []:
            tabs.append({"id": t["id"], "label": t["label"], "html": rewrite_source_links(t["html"], lang)})
        return ov.get("tags") or [], tabs

    def load_lesson_content(lang: str, slug: str, lslug: str) -> tuple[dict, str, dict]:
        en_meta = load_json(DATA_NORM / "lessons" / slug / f"{lslug}.meta.json")
        en_html_p = DATA_NORM / "lessons" / slug / f"{lslug}.html"
        en_html = en_html_p.read_text("utf-8") if en_html_p.is_file() else ""
        if lang == "en":
            meta, raw_html = en_meta, en_html
        else:
            tr_meta = load_json(DATA_TRANS / lang / "lessons" / slug / f"{lslug}.meta.json")
            tr_html_p = DATA_TRANS / lang / "lessons" / slug / f"{lslug}.html"
            raw_html = tr_html_p.read_text("utf-8") if tr_html_p.is_file() else en_html
            meta = tr_meta
        raw_html = rewrite_source_links(raw_html, lang)
        return meta, raw_html, en_meta

    for lang, _lang_label in LANGS:
        ui = ui_by_lang[lang]
        lang_dir = DIST / lang
        lang_dir.mkdir(parents=True, exist_ok=True)
        sitemap_urls.append(f"{BASE_SITE_URL}/{lang}/")
        sitemap_urls.append(f"{BASE_SITE_URL}/{lang}/dashboard/")

        # 1. Catalog Page
        areas = ["AI Fluency", "Grok Bot", "Grok Build"]
        types = ["Article", "eLearning", "Recorded webinar"]
        area_pills = [f'<button type="button" class="pill active" data-filter-area="all">{e(ui["filterAll"])}</button>'] + [
            f'<button type="button" class="pill" data-filter-area="{e(a)}">{e(ui["areas"].get(a, a))}</button>' for a in areas
        ]
        type_pills = [f'<button type="button" class="pill active" data-filter-type="all">{e(ui["filterAll"])}</button>'] + [
            f'<button type="button" class="pill" data-filter-type="{e(t)}">{e(ui["types"].get(t, t))}</button>' for t in types
        ]

        cards_html = []
        manifest_items = []
        for it in items:
            slug = it["slug"]
            detail = items_detail[slug]
            title, desc, lesson_title_map = get_item_trans(lang, it)
            area_lbl = ui["areas"].get(it["productArea"], it["productArea"])
            type_lbl = ui["types"].get(it["contentType"], it["contentType"])
            gated_badge = f'<span class="badge badge-gated">{e(ui["gatedBadge"])}</span>' if not it["isPublic"] else ""
            search_blob = f"{title} {desc} {it['title']} {it['productArea']} {it['contentType']} {slug}"
            lesson_count_txt = f"{it['openLessonCount']} {ui['openLessonsLabel']}" if it["isPublic"] else ui["gatedBadge"]
            open_ls = [l for l in detail["lessons"] if l["access"] == "open"]
            open_slugs_attr = ",".join(l["slug"] for l in open_ls)

            cards_html.append(
                f"""<a class="card" href="/{e(lang)}/{e(slug)}/" data-slug="{e(slug)}" data-area="{e(it['productArea'])}" data-type="{e(it['contentType'])}" data-search="{e(search_blob)}" data-lesson-slugs="{e(open_slugs_attr)}">
  <div class="card-cover">
    <img src="{e(it['coverImage'])}" alt="{e(title)}" loading="lazy" />
  </div>
  <div class="card-body">
    <div class="card-badges">
      <span class="badge badge-accent">{e(area_lbl)}</span>
      <span class="badge">{e(type_lbl)}</span>
      {gated_badge}
    </div>
    <h2 class="card-title">{e(title)}</h2>
    <p class="card-desc">{e(desc)}</p>
    <div class="card-foot">
      <span>{e(lesson_count_txt)}</span>
      <span class="card-progress-pill"></span>
      <span>→</span>
    </div>
  </div>
</a>"""
            )

            manifest_items.append({
                "slug": slug,
                "title": title,
                "description": desc,
                "productArea": it["productArea"],
                "areaLabel": area_lbl,
                "contentType": it["contentType"],
                "typeLabel": type_lbl,
                "coverImage": it["coverImage"],
                "kind": it["kind"],
                "url": f"/{lang}/{slug}/",
                "isStarter": slug in STARTER_SLUGS,
                "openLessons": [
                    {
                        "slug": l["slug"],
                        "title": lesson_title_map.get(l["slug"], l["title"]),
                        "url": f"/{lang}/{slug}/" if it["kind"] == "article" else f"/{lang}/{slug}/{l['slug']}/",
                    }
                    for l in open_ls
                ],
            })

        catalog_body = f"""<main class="catalog-wrap">
  <section class="hero">
    <h1>{e(ui["catalogHeading"])}</h1>
    <p>{e(ui["catalogSubheading"])}</p>
  </section>
  <section class="controls">
    <div class="search-row">
      <input id="catalog-search" class="search-input" type="search" placeholder="{e(ui["searchPlaceholder"])}" />
      <span id="catalog-count" class="count-pill" data-suffix="{e(ui["itemsCountSuffix"])}">{len(items)} {e(ui["itemsCountSuffix"])}</span>
    </div>
    <div class="filter-groups">
      <div class="filter-group"><span class="filter-label">{e(ui["filterAreaLabel"])}:</span>{"".join(area_pills)}</div>
      <div class="filter-group"><span class="filter-label">{e(ui["filterTypeLabel"])}:</span>{"".join(type_pills)}</div>
    </div>
  </section>
  <section class="card-grid">
    {"".join(cards_html)}
  </section>
  <div id="catalog-empty" class="empty-state">{e(ui["noResults"])}</div>
</main>"""

        (lang_dir / "index.html").write_text(
            render_shell(
                lang,
                f'{ui["catalogHeading"]} — {ui["siteTitle"]}',
                ui["catalogSubheading"],
                ui,
                render_topbar(lang, ui, "/", active_nav="catalog"),
                catalog_body,
                "/",
            ),
            encoding="utf-8",
        )

        # 2. Learner Dashboard Page (/<lang>/dashboard/)
        dash_area_pills = [f'<button type="button" class="pill active" data-dash-area="all">{e(ui["filterAll"])}</button>'] + [
            f'<button type="button" class="pill" data-dash-area="{e(a)}">{e(ui["areas"].get(a, a))}</button>' for a in areas
        ]
        manifest_payload = {
            "items": manifest_items,
            "labels": {
                "openLessonsLabel": ui["openLessonsLabel"],
                "continueLearning": ui["continueLearning"],
                "recommendedStart": ui["recommendedStart"],
                "startCourse": ui["startCourse"],
                "resumeCourse": ui["resumeCourse"],
                "reviewCourse": ui["reviewCourse"],
                "saveCourse": ui["saveCourse"],
                "savedCourse": ui["savedCourse"],
                "emptyInProgress": ui["emptyInProgress"],
                "emptySaved": ui["emptySaved"],
                "emptyCompleted": ui["emptyCompleted"],
                "noResults": ui["noResults"],
                "resetConfirm": ui["resetConfirm"],
            },
        }
        # Escape </script> defensively inside embedded JSON
        manifest_json_safe = json.dumps(manifest_payload, ensure_ascii=False).replace("</", "<\\/")

        dash_body = f"""<main class="dash-wrap">
  <section class="hero">
    <h1>{e(ui["dashboardTitle"])}</h1>
    <p>{e(ui["dashboardSubtitle"])}</p>
  </section>

  <section class="kpi-grid">
    <div class="kpi-card">
      <div class="kpi-label">{e(ui["statInProgress"])}</div>
      <div id="kpi-in-progress" class="kpi-value">0</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">{e(ui["statCompleted"])}</div>
      <div id="kpi-completed" class="kpi-value">0</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">{e(ui["statLessonsDone"])}</div>
      <div id="kpi-lessons" class="kpi-value">0 / 0</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">{e(ui["statSaved"])}</div>
      <div id="kpi-saved" class="kpi-value">0</div>
    </div>
  </section>

  <section id="dash-spotlight" class="dash-spotlight"></section>

  <section class="controls">
    <div class="dash-tabs-bar">
      <div class="dash-tabs">
        <button type="button" class="pill active" data-dash-tab="inProgress" data-tab-label="{e(ui["tabInProgress"])}">{e(ui["tabInProgress"])} (0)</button>
        <button type="button" class="pill" data-dash-tab="saved" data-tab-label="{e(ui["tabSaved"])}">{e(ui["tabSaved"])} (0)</button>
        <button type="button" class="pill" data-dash-tab="completed" data-tab-label="{e(ui["tabCompleted"])}">{e(ui["tabCompleted"])} (0)</button>
        <button type="button" class="pill" data-dash-tab="all" data-tab-label="{e(ui["tabAll"])}">{e(ui["tabAll"])} ({len(items)})</button>
      </div>
    </div>
    <div class="search-row">
      <input id="dash-search" class="search-input" type="search" placeholder="{e(ui["searchPlaceholder"])}" />
    </div>
    <div class="filter-groups">
      <div class="filter-group"><span class="filter-label">{e(ui["filterAreaLabel"])}:</span>{"".join(dash_area_pills)}</div>
    </div>
  </section>

  <section id="dash-list" class="dash-list"></section>
  <div id="dash-empty" class="empty-state"></div>

  <section class="dash-tools">
    <button id="dash-export" type="button" class="btn-ghost">{e(ui["exportProgress"])}</button>
    <button id="dash-import-btn" type="button" class="btn-ghost">{e(ui["importProgress"])}</button>
    <input id="dash-import-file" type="file" accept="application/json" style="display:none" />
    <button id="dash-reset" type="button" class="btn-ghost">{e(ui["resetProgress"])}</button>
  </section>

  <script id="groku-manifest" type="application/json">{manifest_json_safe}</script>
</main>"""

        dash_dir = lang_dir / "dashboard"
        dash_dir.mkdir(parents=True, exist_ok=True)
        (dash_dir / "index.html").write_text(
            render_shell(
                lang,
                f'{ui["dashboardTitle"]} — {ui["siteTitle"]}',
                ui["dashboardSubtitle"],
                ui,
                render_topbar(lang, ui, "/dashboard/", active_nav="dashboard"),
                dash_body,
                "/dashboard/",
            ),
            encoding="utf-8",
        )

        # 3. Item Overview & Lesson Pages
        for it in items:
            slug = it["slug"]
            detail = items_detail[slug]
            course_title, course_desc, lesson_title_map = get_item_trans(lang, it)
            lessons = detail["lessons"]
            open_lessons = [l for l in lessons if l["access"] == "open"]

            def build_sidebar(active_lslug: str | None) -> str:
                li_html = []
                for l in lessons:
                    ls = l["slug"]
                    lt = lesson_title_map.get(ls, l["title"])
                    if l["access"] == "open":
                        cls = "syllabus-item active" if ls == active_lslug else "syllabus-item"
                        li_html.append(
                            f'<li class="{cls}" data-lesson-key="{e(slug)}/{e(ls)}"><a href="/{e(lang)}/{e(slug)}/{e(ls)}/"><span class="syllabus-dot"></span><span>{e(lt)}</span></a></li>'
                        )
                    else:
                        li_html.append(
                            f'<li class="syllabus-item"><span class="gated-item"><span class="syllabus-dot">🔒</span><span>{e(lt)}</span></span></li>'
                        )
                overview_link = (
                    f'<a class="sidebar-back" href="/{e(lang)}/{e(slug)}/" style="display:block;margin-bottom:10px">ℹ {e(ui["courseOverview"])}</a>'
                    if it["kind"] != "article"
                    else ""
                )
                return f"""<aside class="sidebar">
  <a class="sidebar-back" href="/{e(lang)}/">← {e(ui["backToCatalog"])}</a>
  <h2 class="sidebar-course-title">{e(course_title)}</h2>
  {overview_link}
  <div class="progress-bar-wrap"><div class="progress-bar-fill"></div></div>
  <div class="syllabus-heading">{e(ui["syllabus"])}</div>
  <ul class="syllabus-list">{"".join(li_html)}</ul>
</aside>"""

            # Standalone Articles keep rendering directly at /<lang>/<slug>/index.html
            if it["kind"] == "article" and open_lessons:
                l = open_lessons[0]
                lslug = l["slug"]
                meta, body_html, en_meta = load_lesson_content(lang, slug, lslug)
                ltitle = meta.get("title") or lesson_title_map.get(lslug, l["title"])
                videos = meta.get("videos") or []
                en_videos = en_meta.get("videos") or []
                body_html = upgrade_mux_embeds(body_html, lang)
                has_mux_in_body = "player.mux.com" in body_html or 'data-provider="mux"' in body_html
                embed_html, transcript_html = render_video_blocks(
                    videos, en_videos, ui, lang=lang, skip_mux_iframe=has_mux_in_body
                )
                audio_html = render_audio_card(audio_items_by_lang[lang].get(f"{slug}/{lslug}"), ui)
                extra_scripts = ""
                if 'data-hls-src="' in body_html or 'data-hls-src="' in embed_html:
                    extra_scripts += '<script src="/assets/hls.min.js"></script>\n  '

                area_lbl = ui["areas"].get(it["productArea"], it["productArea"])
                type_lbl = ui["types"].get(it["contentType"], it["contentType"])

                article_body = f"""<div class="lesson-shell">
  {build_sidebar(lslug)}
  <article class="article-col">
    <div class="article-header">
      <div class="article-meta">
        <span class="badge badge-accent">{e(area_lbl)}</span>
        <span class="badge">{e(type_lbl)}</span>
        <button type="button" class="btn-ghost btn-save" data-save-slug="{e(slug)}" data-save-label="{e(ui["saveCourse"])}" data-saved-label="{e(ui["savedCourse"])}">☆ {e(ui["saveCourse"])}</button>
        <a href="{e(detail['sourceUrl'])}" target="_blank" rel="noopener noreferrer">{e(ui["viewOriginal"])} ↗</a>
      </div>
      <h1>{e(ltitle)}</h1>
    </div>
    {audio_html}
    <div class="lesson-content">
      {embed_html}
      {body_html}
      {transcript_html}
    </div>
    <div class="lesson-nav">
      <button type="button" class="btn-ghost" data-complete-key="{e(slug)}/{e(lslug)}" data-todo-label="{e(ui["markComplete"])}" data-done-label="✓ {e(ui["completed"])}">{e(ui["markComplete"])}</button>
      <div class="lesson-nav-links">
        <a class="btn-ghost" href="/{e(lang)}/dashboard/">{e(ui["navDashboard"])} →</a>
      </div>
    </div>
  </article>
  <aside class="toc-col">
    <div class="toc-title">{e(ui["onThisPage"])}</div>
    <ul id="toc-list" class="toc-list"></ul>
  </aside>
</div>"""

                course_dir = lang_dir / slug
                course_dir.mkdir(parents=True, exist_ok=True)
                (course_dir / "index.html").write_text(
                    render_shell(
                        lang,
                        f"{course_title} — {ui['siteTitle']}",
                        course_desc,
                        ui,
                        render_topbar(lang, ui, f"/{slug}/", breadcrumb=course_title, show_menu_btn=True),
                        article_body,
                        f"/{slug}/",
                        extra_scripts=extra_scripts,
                    ),
                    encoding="utf-8",
                )
                sitemap_urls.append(f"{BASE_SITE_URL}/{lang}/{slug}/")

                # Also keep /<lang>/<slug>/main/ working for backward link compatibility
                lesson_dir = course_dir / lslug
                lesson_dir.mkdir(parents=True, exist_ok=True)
                (lesson_dir / "index.html").write_text(
                    render_shell(
                        lang,
                        f"{ltitle} · {course_title} — {ui['siteTitle']}",
                        course_desc or ltitle,
                        ui,
                        render_topbar(lang, ui, f"/{slug}/{lslug}/", breadcrumb=course_title, show_menu_btn=True),
                        article_body,
                        f"/{slug}/{lslug}/",
                        extra_scripts=extra_scripts,
                    ),
                    encoding="utf-8",
                )
                sitemap_urls.append(f"{BASE_SITE_URL}/{lang}/{slug}/{lslug}/")
                continue

            # Courses & Recorded Webinars: Dedicated Course Overview at /<lang>/<slug>/index.html
            tags, ov_tabs = load_overview(lang, slug)
            area_lbl = ui["areas"].get(it["productArea"], it["productArea"])
            type_lbl = ui["types"].get(it["contentType"], it["contentType"])
            tag_badges = "".join(f'<span class="badge">{e(t)}</span>' for t in tags)

            # Aggregate video count / duration for hero summary card
            vid_count = 0
            wistia_mins = 0
            for l in open_lessons:
                lmeta = load_json(DATA_NORM / "lessons" / slug / f"{l['slug']}.meta.json")
                for v in lmeta.get("videos") or []:
                    vid_count += 1
                    wistia_mins += round((v.get("durationSeconds") or 0) / 60)

            first_open_url = f"/{lang}/{slug}/{open_lessons[0]['slug']}/" if open_lessons else detail["sourceUrl"]
            meta_parts = [f"{len(open_lessons)} {ui['openLessonsLabel']}"]
            if vid_count:
                meta_parts.append(f"{vid_count} {ui['totalVideosLabel']}")
            if wistia_mins:
                meta_parts.append(f"{wistia_mins} {ui['durationMinutes']}")

            ov_sections_html = []
            for tab in ov_tabs:
                ov_sections_html.append(
                    f"""<section class="overview-card lesson-content">
  <h2>{e(tab["label"])}</h2>
  {tab["html"]}
</section>"""
                )

            syllabus_rows = []
            for idx_all, l in enumerate(lessons, 1):
                ls = l["slug"]
                lt = lesson_title_map.get(ls, l["title"])
                if l["access"] == "open":
                    lmeta = load_json(DATA_NORM / "lessons" / slug / f"{ls}.meta.json")
                    v_list = lmeta.get("videos") or []
                    dur_txt = ""
                    if v_list and v_list[0].get("durationSeconds"):
                        dur_txt = f'{round(v_list[0]["durationSeconds"] / 60)} {ui["durationMinutes"]}'
                    kind_txt = ui["watchLabel"] if lmeta.get("type") == "video" else ui["readLabel"]
                    right_txt = f"{dur_txt} · {kind_txt}" if dur_txt else kind_txt
                    syllabus_rows.append(
                        f"""<li>
  <a class="overview-syllabus-row" href="/{e(lang)}/{e(slug)}/{e(ls)}/" data-lesson-key="{e(slug)}/{e(ls)}">
    <div class="overview-syllabus-left">
      <span class="overview-num">{idx_all}</span>
      <span>{e(lt)}</span>
    </div>
    <div class="overview-syllabus-right">
      <span>{e(right_txt)}</span>
      <span>→</span>
    </div>
  </a>
</li>"""
                    )
                else:
                    syllabus_rows.append(
                        f"""<li>
  <a class="overview-syllabus-row" href="{e(detail['sourceUrl'])}" target="_blank" rel="noopener noreferrer">
    <div class="overview-syllabus-left">
      <span class="overview-num">🔒</span>
      <span>{e(lt)}</span>
    </div>
    <div class="overview-syllabus-right">
      <span>{e(ui["quizGatedNote"])} ↗</span>
    </div>
  </a>
</li>"""
                    )

            overview_body = f"""<main class="overview-wrap">
  <div style="margin-bottom:14px"><a class="sidebar-back" href="/{e(lang)}/">← {e(ui["backToCatalog"])}</a></div>
  <section class="course-overview-hero">
    <div>
      <div class="overview-badges">
        <span class="badge badge-accent">{e(area_lbl)}</span>
        <span class="badge">{e(type_lbl)}</span>
        {tag_badges}
      </div>
      <h1>{e(course_title)}</h1>
      <p class="overview-lead">{e(course_desc)}</p>
      <div class="overview-actions">
        <a class="cta-btn cta-btn-inline" href="{e(first_open_url)}" data-course-cta data-start-label="{e(ui["startCourse"])} →" data-resume-label="{e(ui["resumeCourse"])} →" data-review-label="{e(ui["reviewCourse"])} →">{e(ui["startCourse"])} →</a>
        <button type="button" class="btn-ghost btn-save" data-save-slug="{e(slug)}" data-save-label="{e(ui["saveCourse"])}" data-saved-label="{e(ui["savedCourse"])}">☆ {e(ui["saveCourse"])}</button>
        <a class="btn-ghost" href="{e(detail['sourceUrl'])}" target="_blank" rel="noopener noreferrer">{e(ui["viewOriginal"])} ↗</a>
      </div>
    </div>
    <div class="overview-art-card">
      <img src="{e(detail['detailImage'])}" alt="{e(course_title)}" />
      <div class="overview-art-meta">
        <div class="overview-meta-row">
          <span>{e(" · ".join(meta_parts))}</span>
          <span data-overview-progress-text>0 / {len(open_lessons)}</span>
        </div>
        <div class="progress-bar-wrap" style="margin-bottom:0"><div class="progress-bar-fill" data-overview-progress-fill></div></div>
      </div>
    </div>
  </section>

  <div class="overview-sections">
    {"".join(ov_sections_html)}
    <section class="overview-card">
      <h2>{e(ui["syllabus"])}</h2>
      <ul class="overview-syllabus-list">
        {"".join(syllabus_rows)}
      </ul>
    </section>
  </div>
</main>"""

            course_dir = lang_dir / slug
            course_dir.mkdir(parents=True, exist_ok=True)
            (course_dir / "index.html").write_text(
                render_shell(
                    lang,
                    f"{course_title} — {ui['siteTitle']}",
                    course_desc,
                    ui,
                    render_topbar(lang, ui, f"/{slug}/", breadcrumb=course_title),
                    overview_body,
                    f"/{slug}/",
                ),
                encoding="utf-8",
            )
            sitemap_urls.append(f"{BASE_SITE_URL}/{lang}/{slug}/")

            # Build every open lesson page under /<lang>/<slug>/<lesson_slug>/
            for idx, l in enumerate(open_lessons):
                lslug = l["slug"]
                meta, body_html, en_meta = load_lesson_content(lang, slug, lslug)
                ltitle = meta.get("title") or lesson_title_map.get(lslug, l["title"])
                videos = meta.get("videos") or []
                en_videos = en_meta.get("videos") or []

                body_html = upgrade_mux_embeds(body_html, lang)
                has_mux_in_body = "player.mux.com" in body_html or 'data-provider="mux"' in body_html
                embed_html, transcript_html = render_video_blocks(
                    videos, en_videos, ui, lang=lang, skip_mux_iframe=has_mux_in_body
                )
                audio_html = render_audio_card(audio_items_by_lang[lang].get(f"{slug}/{lslug}"), ui)
                extra_scripts = ""
                if 'data-hls-src="' in body_html or 'data-hls-src="' in embed_html:
                    extra_scripts += '<script src="/assets/hls.min.js"></script>\n  '

                prev_link = (
                    f'<a class="btn-ghost" href="/{e(lang)}/{e(slug)}/{e(open_lessons[idx - 1]["slug"])}/">← {e(ui["prevLesson"])}</a>'
                    if idx > 0
                    else f'<a class="btn-ghost" href="/{e(lang)}/{e(slug)}/">← {e(ui["courseOverview"])}</a>'
                )
                next_link = (
                    f'<a class="btn-ghost" href="/{e(lang)}/{e(slug)}/{e(open_lessons[idx + 1]["slug"])}/">{e(ui["nextLesson"])} →</a>'
                    if idx + 1 < len(open_lessons)
                    else f'<a class="btn-ghost" href="/{e(lang)}/dashboard/">{e(ui["navDashboard"])} →</a>'
                )

                lesson_body = f"""<div class="lesson-shell">
  {build_sidebar(lslug)}
  <article class="article-col">
    <div class="article-header">
      <div class="article-meta">
        <span class="badge badge-accent">{e(area_lbl)}</span>
        <span class="badge">{e(type_lbl)}</span>
        <button type="button" class="btn-ghost btn-save" data-save-slug="{e(slug)}" data-save-label="{e(ui["saveCourse"])}" data-saved-label="{e(ui["savedCourse"])}">☆ {e(ui["saveCourse"])}</button>
        <a href="{e(detail['sourceUrl'])}" target="_blank" rel="noopener noreferrer">{e(ui["viewOriginal"])} ↗</a>
      </div>
      <h1>{e(ltitle)}</h1>
    </div>
    {audio_html}
    <div class="lesson-content">
      {embed_html}
      {body_html}
      {transcript_html}
    </div>
    <div class="lesson-nav">
      <button type="button" class="btn-ghost" data-complete-key="{e(slug)}/{e(lslug)}" data-todo-label="{e(ui["markComplete"])}" data-done-label="✓ {e(ui["completed"])}">{e(ui["markComplete"])}</button>
      <div class="lesson-nav-links">
        {prev_link}
        {next_link}
      </div>
    </div>
  </article>
  <aside class="toc-col">
    <div class="toc-title">{e(ui["onThisPage"])}</div>
    <ul id="toc-list" class="toc-list"></ul>
  </aside>
</div>"""

                lesson_rest = f"/{slug}/{lslug}/"
                lesson_page_html = render_shell(
                    lang,
                    f"{ltitle} · {course_title} — {ui['siteTitle']}",
                    course_desc or ltitle,
                    ui,
                    render_topbar(lang, ui, lesson_rest, breadcrumb=course_title, show_menu_btn=True),
                    lesson_body,
                    lesson_rest,
                    extra_scripts=extra_scripts,
                )

                lesson_dir = course_dir / lslug
                lesson_dir.mkdir(parents=True, exist_ok=True)
                (lesson_dir / "index.html").write_text(lesson_page_html, encoding="utf-8")
                sitemap_urls.append(f"{BASE_SITE_URL}/{lang}/{slug}/{lslug}/")

    # Write sitemap.xml
    url_nodes = "\n".join(f"  <url><loc>{e(u)}</loc></url>" for u in sitemap_urls)
    (DIST / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{url_nodes}\n</urlset>\n',
        encoding="utf-8",
    )
    print(f"Built dist/ with {len(sitemap_urls)} URLs across {len(LANGS)} languages.")


if __name__ == "__main__":
    main()
