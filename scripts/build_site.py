#!/usr/bin/env python3
"""Static site generator for Grok University multilingual archive with SEO & GEO outputs."""

from __future__ import annotations

import html
import json
import re
import shutil
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_NORM = ROOT / "data" / "normalized"
DATA_TRANS = ROOT / "data" / "translations"
DATA_SUBS = ROOT / "data" / "subtitles"
ASSETS_SRC = ROOT / "site_assets"
DIST = ROOT / "dist"

DOMAIN = "groku.qiwihui.com"
BASE_SITE_URL = f"https://{DOMAIN}"
DEFAULT_OG_IMAGE = f"{BASE_SITE_URL}/assets/img/6b798ad6de0c.png"
ARCHIVE_DATE = "2026-12-07T00:00:00Z"
BUILD_DATE = datetime.now(timezone.utc).strftime("%Y-%m-%d")

LANGS = [
    ("en", "English"),
    ("zh-CN", "简体中文"),
    ("zh-TW", "繁體中文"),
    ("ja", "日本語"),
    ("ko", "한국어"),
]
OG_LOCALES = {
    "en": "en_US",
    "zh-CN": "zh_CN",
    "zh-TW": "zh_TW",
    "ja": "ja_JP",
    "ko": "ko_KR",
}
STARTER_SLUGS = {
    "ai-foundations",
    "introduction-to-grok-bot",
    "getting-started-with-grok-build",
}
AI_BOTS = [
    "OAI-SearchBot",
    "ChatGPT-User",
    "GPTBot",
    "ClaudeBot",
    "Claude-SearchBot",
    "PerplexityBot",
    "Google-Extended",
    "Applebot-Extended",
]
GOOGLE_TAG_SNIPPET = """  <script async src="https://www.googletagmanager.com/gtm.js?id=GTM-KH6SLLNB"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){dataLayer.push(arguments);}
    gtag('js', new Date());
  </script>"""

_SUB_TEXT_CACHE: dict[tuple[str, str], str] = {}


def e(val: str) -> str:
    return html.escape(val or "", quote=True)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def abs_url(path_or_url: str | None, fallback: str = DEFAULT_OG_IMAGE) -> str:
    val = (path_or_url or "").strip()
    if not val:
        return fallback
    if val.startswith("https://") or val.startswith("http://"):
        return val
    if not val.startswith("/"):
        val = "/" + val
    return f"{BASE_SITE_URL}{val}"


def iso_duration(seconds: float | int | None) -> str:
    sec_total = max(0, int(round(float(seconds or 0))))
    if sec_total <= 0:
        return ""
    h, rem = divmod(sec_total, 3600)
    m, s = divmod(rem, 60)
    parts = ["PT"]
    if h:
        parts.append(f"{h}H")
    if m:
        parts.append(f"{m}M")
    if s or not (h or m):
        parts.append(f"{s}S")
    return "".join(parts)


def load_subtitle_text(lang: str, sub_key: str) -> str:
    cache_key = (lang, sub_key)
    if cache_key in _SUB_TEXT_CACHE:
        return _SUB_TEXT_CACHE[cache_key]
    p = DATA_SUBS / lang / f"{sub_key}.json"
    if not p.is_file():
        _SUB_TEXT_CACHE[cache_key] = ""
        return ""
    cues = load_json(p).get("cues") or []
    sep = "" if lang in ("zh-CN", "zh-TW", "ja") else " "
    joined = re.sub(r"\s+", " ", sep.join(str(c.get("text") or "").strip() for c in cues)).strip()
    _SUB_TEXT_CACHE[cache_key] = joined
    return joined


def truncate_text(text: str, lang: str) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return ""
    limit = 110 if lang in ("zh-CN", "zh-TW", "ja", "ko") else 158
    if len(clean) <= limit:
        return clean
    if lang in ("zh-CN", "zh-TW", "ja", "ko"):
        return clean[: limit - 1].rstrip("，。、；： ") + "…"
    cut = clean[: limit - 1]
    sp = cut.rfind(" ")
    if sp > 80:
        cut = cut[:sp]
    return cut.rstrip(".,;: ") + "…"


def extract_meta_description(
    html_str: str,
    fallback: str,
    subtitle_text: str = "",
    lang: str = "en",
) -> str:
    cleaned = re.sub(r"<(pre|figure|script|style)\b[^>]*>.*?</\1>", " ", html_str or "", flags=re.S | re.I)
    lede_m = re.search(r'<p\b[^>]*class="[^"]*lede[^"]*"[^>]*>(.*?)</p>', cleaned, flags=re.S | re.I)
    candidate = ""
    if lede_m:
        candidate = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", lede_m.group(1)))).strip()
    if len(candidate) < 45:
        paras = [
            re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", p))).strip()
            for p in re.findall(r"<p\b[^>]*>(.*?)</p>", cleaned, flags=re.S | re.I)
        ]
        joined_p = " ".join(p for p in paras if p)
        if len(joined_p) >= len(candidate):
            candidate = joined_p
    if len(candidate) < 45 and subtitle_text:
        candidate = subtitle_text
    if len(candidate) < 20:
        candidate = fallback or ""
    return truncate_text(candidate or fallback, lang)


class HTMLToMarkdown(HTMLParser):
    """Lightweight stdlib HTML-to-Markdown converter for GEO llms-full and index.md files."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.in_pre = False
        self.in_code = False
        self.list_stack: list[tuple[str, int]] = []
        self.link_stack: list[tuple[str, list[str]]] = []
        self.in_table = False
        self.table_rows: list[list[str]] = []
        self.current_row: list[str] | None = None
        self.current_cell: list[str] | None = None

    def _emit(self, txt: str) -> None:
        if self.skip_depth > 0:
            return
        if self.current_cell is not None:
            self.current_cell.append(txt)
        elif self.link_stack:
            self.link_stack[-1][1].append(txt)
        else:
            self.parts.append(txt)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        attr_d = dict(attrs)
        if tag in ("script", "style", "iframe", "video", "audio", "button", "svg"):
            self.skip_depth += 1
            return
        if self.skip_depth > 0:
            return

        if tag in ("h1", "h2", "h3", "h4"):
            lvl = int(tag[1]) + 1  # Keep document H1 for page title, demote body headings by 1
            lvl = min(lvl, 4)
            self._emit(f"\n\n{'#' * lvl} ")
        elif tag == "p":
            self._emit("\n\n")
        elif tag == "br":
            self._emit("\n")
        elif tag == "hr":
            self._emit("\n\n---\n\n")
        elif tag == "blockquote":
            self._emit("\n\n> ")
        elif tag == "pre":
            self.in_pre = True
            self._emit("\n\n```\n")
        elif tag == "code":
            if not self.in_pre:
                self.in_code = True
                self._emit("`")
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag == "ul":
            self.list_stack.append(("ul", 0))
            self._emit("\n")
        elif tag == "ol":
            self.list_stack.append(("ol", 0))
            self._emit("\n")
        elif tag == "li":
            indent = "  " * max(0, len(self.list_stack) - 1)
            if self.list_stack and self.list_stack[-1][0] == "ol":
                kind, cnt = self.list_stack[-1]
                cnt += 1
                self.list_stack[-1] = (kind, cnt)
                self._emit(f"\n{indent}{cnt}. ")
            else:
                self._emit(f"\n{indent}- ")
        elif tag == "a":
            href = (attr_d.get("href") or "").strip()
            self.link_stack.append((href, []))
        elif tag == "img":
            alt = (attr_d.get("alt") or "").strip()
            src = (attr_d.get("src") or "").strip()
            if alt:
                self._emit(f"[Image: {alt}]")
            elif src:
                self._emit(f"[Image: {src}]")
        elif tag == "table":
            self.in_table = True
            self.table_rows = []
        elif tag == "tr" and self.in_table:
            self.current_row = []
        elif tag in ("th", "td") and self.in_table and self.current_row is not None:
            self.current_cell = []
        elif tag == "gb-prompt-demo":
            title = (attr_d.get("title") or "Prompt Demo").strip()
            self._emit(f"\n\n**{title}**\n")
        elif tag == "gb-user":
            self._emit("\n- **User**: ")
        elif tag == "gb-agent":
            self._emit("\n- **Grok Bot**: ")
        elif tag in ("gb-file", "gb-file-ref"):
            self._emit("`")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in ("script", "style", "iframe", "video", "audio", "button", "svg"):
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth > 0:
            return

        if tag in ("h1", "h2", "h3", "h4", "p", "blockquote"):
            self._emit("\n\n")
        elif tag == "pre":
            if self.in_pre:
                self.in_pre = False
                self._emit("\n```\n\n")
        elif tag == "code":
            if self.in_code and not self.in_pre:
                self.in_code = False
                self._emit("`")
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag in ("ul", "ol"):
            if self.list_stack:
                self.list_stack.pop()
            self._emit("\n\n")
        elif tag == "a":
            if self.link_stack:
                href, label_parts = self.link_stack.pop()
                label = re.sub(r"\s+", " ", "".join(label_parts)).strip()
                if href and href.startswith("/"):
                    href = f"{BASE_SITE_URL}{href}"
                if label and href:
                    self._emit(f"[{label}]({href})")
                elif label:
                    self._emit(label)
        elif tag in ("th", "td") and self.in_table and self.current_row is not None and self.current_cell is not None:
            cell_txt = re.sub(r"\s+", " ", "".join(self.current_cell)).strip()
            self.current_cell = None
            self.current_row.append(cell_txt.replace("|", "\\|"))
        elif tag == "tr" and self.in_table and self.current_row is not None:
            if any(self.current_row):
                self.table_rows.append(self.current_row)
            self.current_row = None
        elif tag == "table" and self.in_table:
            self.in_table = False
            if self.table_rows:
                cols = max(len(r) for r in self.table_rows)
                norm_rows = [r + [""] * (cols - len(r)) for r in self.table_rows]
                lines = [
                    "| " + " | ".join(norm_rows[0]) + " |",
                    "| " + " | ".join("---" for _ in range(cols)) + " |",
                ]
                for row in norm_rows[1:]:
                    lines.append("| " + " | ".join(row) + " |")
                self._emit("\n\n" + "\n".join(lines) + "\n\n")
            self.table_rows = []
        elif tag in ("gb-file", "gb-file-ref"):
            self._emit("`")

    def handle_data(self, data: str) -> None:
        if self.skip_depth > 0:
            return
        if self.in_pre:
            self._emit(data)
        else:
            collapsed = re.sub(r"[ \t\r\n]+", " ", data)
            self._emit(collapsed)


def html_to_markdown(raw_html: str) -> str:
    parser = HTMLToMarkdown()
    parser.feed(raw_html or "")
    parser.close()
    txt = "".join(parser.parts)
    txt = re.sub(r"[ \t]+\n", "\n", txt)
    txt = re.sub(r"\n{3,}", "\n\n", txt)
    return txt.strip()


def count_words(text: str) -> int:
    cjk = len(re.findall(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", text or ""))
    latin = len(re.findall(r"[A-Za-z0-9_]+", text or ""))
    return max(1, cjk + latin)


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
    og_type: str = "website",
    og_image: str = DEFAULT_OG_IMAGE,
    robots: str = "index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1",
    canonical_override: str | None = None,
    include_alternates: bool = True,
    markdown_href: str | None = None,
    json_ld: dict | None = None,
) -> str:
    canonical_url = canonical_override if canonical_override is not None else f"{BASE_SITE_URL}/{lang}{canonical_path}"
    canonical_tag = f'<link rel="canonical" href="{e(canonical_url)}" />' if canonical_url else ""

    hreflang_lines = []
    if include_alternates:
        for code, _ in LANGS:
            hreflang_lines.append(
                f'<link rel="alternate" hreflang="{e(code)}" href="{BASE_SITE_URL}/{e(code)}{e(canonical_path)}" />'
            )
        hreflang_lines.append(
            f'<link rel="alternate" hreflang="x-default" href="{BASE_SITE_URL}/en{e(canonical_path)}" />'
        )
    hreflangs = "\n  ".join(hreflang_lines)

    og_alt_locales = "\n  ".join(
        f'<meta property="og:locale:alternate" content="{e(OG_LOCALES[code])}" />'
        for code, _ in LANGS
        if code != lang
    )
    og_url = canonical_url or f"{BASE_SITE_URL}/{lang}{canonical_path}"
    md_tag = (
        f'<link rel="alternate" type="text/markdown" title="Markdown" href="{e(markdown_href)}" />'
        if markdown_href
        else ""
    )
    ld_tag = ""
    if json_ld:
        safe_ld = json.dumps(json_ld, ensure_ascii=False).replace("</", "<\\/")
        ld_tag = f'<script type="application/ld+json">{safe_ld}</script>'

    return f"""<!DOCTYPE html>
<html lang="{e(lang)}">
<head>
  <meta charset="utf-8" />
{GOOGLE_TAG_SNIPPET}
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="theme-color" media="(prefers-color-scheme: light)" content="#ffffff" />
  <meta name="theme-color" media="(prefers-color-scheme: dark)" content="#0c0d10" />
  <title>{e(title)}</title>
  <meta name="description" content="{e(desc)}" />
  <meta name="robots" content="{e(robots)}" />
  <link rel="icon" href="/assets/favicon.svg" type="image/svg+xml" />
  {canonical_tag}
  {hreflangs}
  <meta property="og:site_name" content="{e(ui["siteTitle"])}" />
  <meta property="og:type" content="{e(og_type)}" />
  <meta property="og:title" content="{e(title)}" />
  <meta property="og:description" content="{e(desc)}" />
  <meta property="og:url" content="{e(og_url)}" />
  <meta property="og:locale" content="{e(OG_LOCALES[lang])}" />
  {og_alt_locales}
  <meta property="og:image" content="{e(og_image)}" />
  <meta property="og:image:alt" content="{e(title)}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="{e(title)}" />
  <meta name="twitter:description" content="{e(desc)}" />
  <meta name="twitter:image" content="{e(og_image)}" />
  {md_tag}
  <link rel="alternate" type="text/plain" title="LLMs Index" href="{BASE_SITE_URL}/llms.txt" />
  <link rel="stylesheet" href="/assets/style.css" />
  {ld_tag}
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
    <p>{e(ui["footerAttribution"])} · <a href="https://learn.grok.com/catalog" target="_blank" rel="noopener noreferrer">learn.grok.com/catalog</a> · <a href="/llms.txt">llms.txt</a></p>
  </footer>
  {extra_scripts}
  <script src="/assets/app.js"></script>
</body>
</html>
"""


def has_synced_sub(sub_key: str, lang: str) -> bool:
    return (ASSETS_SRC / "subs" / f"{sub_key}.{lang}.vtt").is_file()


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


def upgrade_mux_embeds(body_html: str, lang: str) -> str:
    def _repl(match: re.Match) -> str:
        mux_id = match.group(1)
        if has_synced_sub(f"mux-{mux_id}", lang):
            return render_synced_video_player("mux", mux_id, lang)
        return match.group(0)

    updated = re.sub(
        r'<figure[^>]*>\s*<iframe[^>]+src="https://player\.mux\.com/([A-Za-z0-9_-]+)[^"]*"[^>]*></iframe>\s*</figure>',
        _repl,
        body_html,
        flags=re.I | re.S,
    )
    updated = re.sub(
        r'<iframe[^>]+src="https://player\.mux\.com/([A-Za-z0-9_-]+)[^"]*"[^>]*></iframe>',
        _repl,
        updated,
        flags=re.I | re.S,
    )
    return updated


def render_video_blocks(
    videos: list[dict],
    ui: dict,
    lang: str = "en",
    skip_mux_iframe: bool = False,
) -> str:
    """Return HTML embeds for videos (with in-video WebVTT <track> subtitles)."""
    embeds: list[str] = []

    for v in videos:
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

    return "\n".join(embeds)


def rewrite_source_links(raw_html: str, lang: str) -> str:
    return re.sub(
        r'href="(?:https://learn\.grok\.com)?/(?:courses|learn/article)/([a-z0-9-]+)/?"',
        rf'href="/{lang}/\1/"',
        raw_html,
    )


def breadcrumb_ld(url: str, crumbs: list[tuple[str, str]]) -> dict:
    return {
        "@type": "BreadcrumbList",
        "@id": f"{url}#breadcrumb",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": idx,
                "name": name,
                "item": item_url,
            }
            for idx, (name, item_url) in enumerate(crumbs, 1)
        ],
    }


def audio_ld(audio_entry: dict | None, name: str, lang: str) -> dict | None:
    if not audio_entry:
        return None
    obj = {
        "@type": "AudioObject",
        "name": name,
        "contentUrl": abs_url(audio_entry["path"]),
        "encodingFormat": "audio/mpeg",
        "inLanguage": lang,
    }
    dur = iso_duration(audio_entry.get("durationSeconds"))
    if dur:
        obj["duration"] = dur
    return obj


def video_lds(videos: list[dict], lang: str, fallback_title: str, fallback_desc: str, fallback_thumb: str) -> list[dict]:
    out: list[dict] = []
    for v in videos:
        provider = v.get("provider")
        vid = v.get("id") or ""
        if provider not in ("mux", "wistia") or not vid:
            continue
        sub_key = f"{provider}-{vid}"
        sub_txt = load_subtitle_text(lang, sub_key)
        thumb = f"https://image.mux.com/{vid}/thumbnail.jpg" if provider == "mux" else fallback_thumb
        content_u = f"https://stream.mux.com/{vid}.m3u8" if provider == "mux" else f"https://fast.wistia.net/embed/medias/{vid}.m3u8"
        embed_u = v.get("embedUrl") or (
            f"https://player.mux.com/{vid}" if provider == "mux" else f"https://fast.wistia.net/embed/iframe/{vid}"
        )
        vobj: dict = {
            "@type": "VideoObject",
            "name": v.get("title") or fallback_title,
            "description": truncate_text(sub_txt or fallback_desc or fallback_title, lang),
            "thumbnailUrl": thumb,
            "uploadDate": ARCHIVE_DATE,
            "contentUrl": content_u,
            "embedUrl": embed_u,
            "inLanguage": lang,
        }
        dur = iso_duration(v.get("durationSeconds"))
        if dur:
            vobj["duration"] = dur
        if sub_txt:
            vobj["transcript"] = sub_txt
        out.append(vobj)
    return out


def build_robots_txt() -> str:
    lines = [
        "User-agent: *",
        "Allow: /",
        "",
    ]
    for bot in AI_BOTS:
        lines.append(f"User-agent: {bot}")
        lines.append("Allow: /")
        lines.append("")
    lines.append(f"Sitemap: {BASE_SITE_URL}/sitemap.xml")
    lines.append(f"# LLMs directory: {BASE_SITE_URL}/llms.txt")
    return "\n".join(lines) + "\n"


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
    if (ASSETS_SRC / "favicon.svg").is_file():
        shutil.copy2(ASSETS_SRC / "favicon.svg", dist_assets / "favicon.svg")
        shutil.copy2(ASSETS_SRC / "favicon.svg", DIST / "favicon.svg")
    for folder in ("img", "audio", "subs"):
        if (ASSETS_SRC / folder).exists():
            shutil.copytree(ASSETS_SRC / folder, dist_assets / folder)

    audio_items_by_lang = {}
    for code, _ in LANGS:
        man_p = ROOT / "data" / "audio" / code / "manifest.json"
        audio_items_by_lang[code] = load_json(man_p).get("items", {}) if man_p.is_file() else {}

    # Root files for GitHub Pages & Crawlers
    (DIST / "CNAME").write_text(f"{DOMAIN}\n", encoding="utf-8")
    (DIST / ".nojekyll").write_text("", encoding="utf-8")
    (DIST / "robots.txt").write_text(build_robots_txt(), encoding="utf-8")

    norm_cat = load_json(DATA_NORM / "catalog.json")
    items = norm_cat["items"]
    items_detail = {it["slug"]: load_json(DATA_NORM / "items" / f"{it['slug']}.json") for it in items}

    # Preload UI & translations
    ui_by_lang = {code: load_json(DATA_TRANS / code / "ui.json") for code, _ in LANGS}
    cat_by_lang = {
        code: (load_json(DATA_TRANS / code / "catalog.json")["items"] if code != "en" else {})
        for code, _ in LANGS
    }

    canonical_paths_by_lang: dict[str, list[str]] = {code: [] for code, _ in LANGS}

    # Root index.html with language detection + SEO metadata + static links
    lang_links = " ".join(f'<a class="btn-ghost" href="/{e(c)}/">{e(lbl)}</a>' for c, lbl in LANGS)
    root_hreflangs = "\n  ".join(
        [f'<link rel="alternate" hreflang="{e(c)}" href="{BASE_SITE_URL}/{e(c)}/" />' for c, _ in LANGS]
        + [f'<link rel="alternate" hreflang="x-default" href="{BASE_SITE_URL}/en/" />']
    )
    en_ui = ui_by_lang["en"]
    (DIST / "index.html").write_text(
        f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
{GOOGLE_TAG_SNIPPET}
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta name="theme-color" media="(prefers-color-scheme: light)" content="#ffffff" />
  <meta name="theme-color" media="(prefers-color-scheme: dark)" content="#0c0d10" />
  <title>Grok University — Multilingual Archive</title>
  <meta name="description" content="{e(en_ui["catalogSubheading"])}" />
  <meta name="robots" content="noindex, follow" />
  <link rel="icon" href="/assets/favicon.svg" type="image/svg+xml" />
  <link rel="canonical" href="{BASE_SITE_URL}/en/" />
  {root_hreflangs}
  <meta property="og:site_name" content="{e(en_ui["siteTitle"])}" />
  <meta property="og:type" content="website" />
  <meta property="og:title" content="Grok University — Multilingual Archive" />
  <meta property="og:description" content="{e(en_ui["catalogSubheading"])}" />
  <meta property="og:url" content="{BASE_SITE_URL}/en/" />
  <meta property="og:image" content="{e(DEFAULT_OG_IMAGE)}" />
  <meta name="twitter:card" content="summary_large_image" />
  <meta name="twitter:title" content="Grok University — Multilingual Archive" />
  <meta name="twitter:description" content="{e(en_ui["catalogSubheading"])}" />
  <meta name="twitter:image" content="{e(DEFAULT_OG_IMAGE)}" />
  <link rel="alternate" type="text/plain" title="LLMs Index" href="{BASE_SITE_URL}/llms.txt" />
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

    # 404.html (noindex, nofollow, no misleading canonical or alternates)
    (DIST / "404.html").write_text(
        render_shell(
            "en",
            "404 — Grok University",
            "Page not found",
            en_ui,
            render_topbar("en", en_ui, "/"),
            '<main class="catalog-wrap" style="text-align:center;padding:96px 20px"><h1>404</h1><p style="color:var(--text-muted)">Page not found.</p><a class="cta-btn" href="/en/">Back to Catalog</a></main>',
            "/",
            robots="noindex, nofollow",
            canonical_override="",
            include_alternates=False,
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

    root_en_directory_sections: dict[str, list[str]] = {}

    for lang, lang_label in LANGS:
        ui = ui_by_lang[lang]
        lang_dir = DIST / lang
        lang_dir.mkdir(parents=True, exist_ok=True)
        canonical_paths_by_lang[lang].append("/")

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
        item_list_ld = []
        llms_dir_by_area: dict[str, list[str]] = {a: [] for a in areas}
        llms_full_sections: list[str] = [
            f"# {ui['catalogHeading']} ({lang_label})",
            "",
            f"> {ui['catalogSubheading']}",
            "",
            f"- Source: https://learn.grok.com/catalog",
            f"- Archive URL: {BASE_SITE_URL}/{lang}/",
            f"- Index: {BASE_SITE_URL}/{lang}/llms.txt",
            "",
        ]

        for pos, it in enumerate(items, 1):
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

            item_list_ld.append({
                "@type": "ListItem",
                "position": pos,
                "name": title,
                "url": f"{BASE_SITE_URL}/{lang}/{slug}/",
                "description": desc,
            })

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

        catalog_url = f"{BASE_SITE_URL}/{lang}/"
        catalog_ld = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "WebSite",
                    "@id": f"{catalog_url}#website",
                    "name": ui["siteTitle"],
                    "url": catalog_url,
                    "inLanguage": lang,
                    "description": ui["catalogSubheading"],
                },
                {
                    "@type": "CollectionPage",
                    "@id": f"{catalog_url}#webpage",
                    "name": f'{ui["catalogHeading"]} — {ui["siteTitle"]}',
                    "url": catalog_url,
                    "description": ui["catalogSubheading"],
                    "inLanguage": lang,
                    "isPartOf": {"@id": f"{catalog_url}#website"},
                    "mainEntity": {"@id": f"{catalog_url}#itemlist"},
                },
                {
                    "@type": "ItemList",
                    "@id": f"{catalog_url}#itemlist",
                    "numberOfItems": len(item_list_ld),
                    "itemListElement": item_list_ld,
                },
            ],
        }

        (lang_dir / "index.html").write_text(
            render_shell(
                lang,
                f'{ui["catalogHeading"]} — {ui["siteTitle"]}',
                ui["catalogSubheading"],
                ui,
                render_topbar(lang, ui, "/", active_nav="catalog"),
                catalog_body,
                "/",
                markdown_href=f"{BASE_SITE_URL}/{lang}/llms.txt",
                json_ld=catalog_ld,
            ),
            encoding="utf-8",
        )

        # 2. Learner Dashboard Page (/<lang>/dashboard/) -> noindex, follow; excluded from sitemap.xml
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
                robots="noindex, follow",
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
            area_key = it["productArea"]
            area_lbl = ui["areas"].get(area_key, area_key)
            type_lbl = ui["types"].get(it["contentType"], it["contentType"])
            cover_abs = abs_url(detail.get("detailImage") or it["coverImage"])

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

            # Standalone Articles render canonically at /<lang>/<slug>/index.html
            if it["kind"] == "article" and open_lessons:
                l = open_lessons[0]
                lslug = l["slug"]
                meta, body_html, _ = load_lesson_content(lang, slug, lslug)
                ltitle = meta.get("title") or lesson_title_map.get(lslug, l["title"])
                videos = meta.get("videos") or []
                body_html = upgrade_mux_embeds(body_html, lang)
                has_mux_in_body = "player.mux.com" in body_html or 'data-provider="mux"' in body_html
                embed_html = render_video_blocks(
                    videos, ui, lang=lang, skip_mux_iframe=has_mux_in_body
                )
                audio_entry = audio_items_by_lang[lang].get(f"{slug}/{lslug}")
                audio_html = render_audio_card(audio_entry, ui)
                extra_scripts = ""
                if 'data-hls-src="' in body_html or 'data-hls-src="' in embed_html:
                    extra_scripts += '<script src="/assets/hls.min.js"></script>\n  '

                article_body = f"""<main class="lesson-shell">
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
</main>"""

                article_md_body = html_to_markdown(body_html)
                article_desc = extract_meta_description(body_html, course_desc, "", lang)
                article_url = f"{BASE_SITE_URL}/{lang}/{slug}/"
                article_md_url = f"{article_url}index.md"
                article_entity: dict = {
                    "@type": "TechArticle",
                    "@id": f"{article_url}#article",
                    "headline": course_title,
                    "description": article_desc,
                    "inLanguage": lang,
                    "url": article_url,
                    "mainEntityOfPage": article_url,
                    "image": cover_abs,
                    "wordCount": count_words(article_md_body),
                    "datePublished": ARCHIVE_DATE,
                    "dateModified": BUILD_DATE,
                    "author": {"@type": "Organization", "name": "xAI / Grok University"},
                    "publisher": {"@type": "Organization", "name": "Grok University Archive", "url": BASE_SITE_URL},
                    "isBasedOn": detail["sourceUrl"],
                    "articleSection": area_lbl,
                }
                a_obj = audio_ld(audio_entry, ltitle, lang)
                if a_obj:
                    article_entity["audio"] = a_obj
                article_ld = {
                    "@context": "https://schema.org",
                    "@graph": [
                        article_entity,
                        breadcrumb_ld(
                            article_url,
                            [(ui["navCatalog"], f"{BASE_SITE_URL}/{lang}/"), (course_title, article_url)],
                        ),
                    ],
                }

                course_dir = lang_dir / slug
                course_dir.mkdir(parents=True, exist_ok=True)
                (course_dir / "index.html").write_text(
                    render_shell(
                        lang,
                        f"{course_title} — {ui['siteTitle']}",
                        article_desc,
                        ui,
                        render_topbar(lang, ui, f"/{slug}/", breadcrumb=course_title, show_menu_btn=True),
                        article_body,
                        f"/{slug}/",
                        extra_scripts=extra_scripts,
                        og_type="article",
                        og_image=cover_abs,
                        markdown_href=article_md_url,
                        json_ld=article_ld,
                    ),
                    encoding="utf-8",
                )
                canonical_paths_by_lang[lang].append(f"/{slug}/")

                # Markdown twin for article
                md_lines = [
                    f"# {ltitle}",
                    "",
                    f"- **Category**: {area_lbl} · {type_lbl}",
                    f"- **URL**: {article_url}",
                    f"- **Source**: {detail['sourceUrl']}",
                ]
                if audio_entry:
                    md_lines.append(f"- **Audio**: {abs_url(audio_entry['path'])}")
                md_lines.extend(["", f"> {course_desc}", "", article_md_body, ""])
                article_md_text = "\n".join(md_lines)
                (course_dir / "index.md").write_text(article_md_text, encoding="utf-8")

                llms_dir_by_area.setdefault(area_key, []).append(
                    f"- [{course_title}]({article_md_url}) ([HTML]({article_url})): {course_desc}"
                )
                llms_full_sections.extend(["---", "", article_md_text])

                # Keep /<lang>/<slug>/main/ working for backward link compatibility (noindex, canonical -> parent article)
                lesson_dir = course_dir / lslug
                lesson_dir.mkdir(parents=True, exist_ok=True)
                (lesson_dir / "index.html").write_text(
                    render_shell(
                        lang,
                        f"{ltitle} · {course_title} — {ui['siteTitle']}",
                        article_desc,
                        ui,
                        render_topbar(lang, ui, f"/{slug}/{lslug}/", breadcrumb=course_title, show_menu_btn=True),
                        article_body,
                        f"/{slug}/{lslug}/",
                        extra_scripts=extra_scripts,
                        og_type="article",
                        og_image=cover_abs,
                        robots="noindex, follow",
                        canonical_override=article_url,
                        include_alternates=False,
                    ),
                    encoding="utf-8",
                )
                continue

            # Courses & Recorded Webinars: Dedicated Course Overview at /<lang>/<slug>/index.html
            tags, ov_tabs = load_overview(lang, slug)
            tag_badges = "".join(f'<span class="badge">{e(t)}</span>' for t in tags)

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
            ov_md_sections = []
            for tab in ov_tabs:
                ov_sections_html.append(
                    f"""<section class="overview-card lesson-content">
  <h2>{e(tab["label"])}</h2>
  {tab["html"]}
</section>"""
                )
                ov_md_sections.extend([f"## {tab['label']}", "", html_to_markdown(tab["html"]), ""])

            syllabus_rows = []
            syllabus_md_lines = []
            has_part_ld = []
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
                    lesson_abs = f"{BASE_SITE_URL}/{lang}/{slug}/{ls}/"
                    syllabus_md_lines.append(f"{idx_all}. [{lt}]({lesson_abs}index.md) ({right_txt})")
                    has_part_ld.append({
                        "@type": "LearningResource",
                        "name": lt,
                        "url": lesson_abs,
                    })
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
                    syllabus_md_lines.append(f"{idx_all}. {lt} ({ui['quizGatedNote']})")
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

            course_url = f"{BASE_SITE_URL}/{lang}/{slug}/"
            course_md_url = f"{course_url}index.md"
            course_ld: dict = {
                "@context": "https://schema.org",
                "@graph": [
                    {
                        "@type": "Course",
                        "@id": f"{course_url}#course",
                        "name": course_title,
                        "description": truncate_text(course_desc, lang),
                        "inLanguage": lang,
                        "url": course_url,
                        "image": cover_abs,
                        "provider": {"@type": "Organization", "name": "Grok University (xAI)"},
                        "keywords": ", ".join([area_lbl, type_lbl] + list(tags)),
                        "isBasedOn": detail["sourceUrl"],
                        "hasPart": has_part_ld,
                    },
                    breadcrumb_ld(
                        course_url,
                        [(ui["navCatalog"], f"{BASE_SITE_URL}/{lang}/"), (course_title, course_url)],
                    ),
                ],
            }

            course_dir = lang_dir / slug
            course_dir.mkdir(parents=True, exist_ok=True)
            (course_dir / "index.html").write_text(
                render_shell(
                    lang,
                    f"{course_title} — {ui['siteTitle']}",
                    truncate_text(course_desc, lang),
                    ui,
                    render_topbar(lang, ui, f"/{slug}/", breadcrumb=course_title),
                    overview_body,
                    f"/{slug}/",
                    og_type="article",
                    og_image=cover_abs,
                    markdown_href=course_md_url,
                    json_ld=course_ld,
                ),
                encoding="utf-8",
            )
            canonical_paths_by_lang[lang].append(f"/{slug}/")

            # Markdown twin for course overview
            ov_md_lines = [
                f"# {course_title}",
                "",
                f"- **Category**: {area_lbl} · {type_lbl}",
                f"- **Summary**: {' · '.join(meta_parts)}",
                f"- **URL**: {course_url}",
                f"- **Source**: {detail['sourceUrl']}",
                "",
                f"> {course_desc}",
                "",
                *ov_md_sections,
                f"## {ui['syllabus']}",
                "",
                *syllabus_md_lines,
                "",
            ]
            ov_md_text = "\n".join(ov_md_lines)
            (course_dir / "index.md").write_text(ov_md_text, encoding="utf-8")

            llms_dir_by_area.setdefault(area_key, []).append(
                f"- [{course_title}]({course_md_url}) ([HTML]({course_url})): {course_desc}"
            )
            llms_full_sections.extend(["---", "", ov_md_text])

            # Build every open lesson page under /<lang>/<slug>/<lesson_slug>/
            for idx, l in enumerate(open_lessons):
                lslug = l["slug"]
                meta, body_html, _ = load_lesson_content(lang, slug, lslug)
                ltitle = meta.get("title") or lesson_title_map.get(lslug, l["title"])
                videos = meta.get("videos") or []

                body_html = upgrade_mux_embeds(body_html, lang)
                has_mux_in_body = "player.mux.com" in body_html or 'data-provider="mux"' in body_html
                embed_html = render_video_blocks(
                    videos, ui, lang=lang, skip_mux_iframe=has_mux_in_body
                )
                audio_entry = audio_items_by_lang[lang].get(f"{slug}/{lslug}")
                audio_html = render_audio_card(audio_entry, ui)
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

                lesson_body = f"""<main class="lesson-shell">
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
</main>"""

                first_sub_text = ""
                lesson_og_image = cover_abs
                for v in videos:
                    prov = v.get("provider")
                    vid = v.get("id") or ""
                    if prov in ("mux", "wistia") and vid:
                        if not first_sub_text:
                            first_sub_text = load_subtitle_text(lang, f"{prov}-{vid}")
                        if prov == "mux" and lesson_og_image == cover_abs:
                            lesson_og_image = f"https://image.mux.com/{vid}/thumbnail.jpg"

                lesson_desc = extract_meta_description(body_html, f"{ltitle} — {course_desc}", first_sub_text, lang)
                lesson_rest = f"/{slug}/{lslug}/"
                lesson_url = f"{BASE_SITE_URL}/{lang}{lesson_rest}"
                lesson_md_url = f"{lesson_url}index.md"
                v_lds = video_lds(videos, lang, ltitle, lesson_desc, lesson_og_image)
                a_ld = audio_ld(audio_entry, ltitle, lang)

                lr_entity: dict = {
                    "@type": "LearningResource",
                    "@id": f"{lesson_url}#resource",
                    "name": ltitle,
                    "description": lesson_desc,
                    "inLanguage": lang,
                    "url": lesson_url,
                    "mainEntityOfPage": lesson_url,
                    "image": lesson_og_image,
                    "learningResourceType": type_lbl,
                    "datePublished": ARCHIVE_DATE,
                    "dateModified": BUILD_DATE,
                    "isPartOf": {"@type": "Course", "@id": f"{course_url}#course", "name": course_title, "url": course_url},
                    "isBasedOn": detail["sourceUrl"],
                }
                if a_ld:
                    lr_entity["audio"] = a_ld
                if v_lds:
                    lr_entity["video"] = v_lds[0] if len(v_lds) == 1 else v_lds

                lesson_ld = {
                    "@context": "https://schema.org",
                    "@graph": [
                        lr_entity,
                        breadcrumb_ld(
                            lesson_url,
                            [
                                (ui["navCatalog"], f"{BASE_SITE_URL}/{lang}/"),
                                (course_title, course_url),
                                (ltitle, lesson_url),
                            ],
                        ),
                    ],
                }

                lesson_page_html = render_shell(
                    lang,
                    f"{ltitle} · {course_title} — {ui['siteTitle']}",
                    lesson_desc,
                    ui,
                    render_topbar(lang, ui, lesson_rest, breadcrumb=course_title, show_menu_btn=True),
                    lesson_body,
                    lesson_rest,
                    extra_scripts=extra_scripts,
                    og_type="article",
                    og_image=lesson_og_image,
                    markdown_href=lesson_md_url,
                    json_ld=lesson_ld,
                )

                lesson_dir = course_dir / lslug
                lesson_dir.mkdir(parents=True, exist_ok=True)
                (lesson_dir / "index.html").write_text(lesson_page_html, encoding="utf-8")
                canonical_paths_by_lang[lang].append(lesson_rest)

                # Markdown twin for course lesson (includes video spoken transcript)
                l_md_lines = [
                    f"# {ltitle}",
                    "",
                    f"- **Course**: [{course_title}]({course_url})",
                    f"- **Category**: {area_lbl} · {type_lbl}",
                    f"- **URL**: {lesson_url}",
                    f"- **Source**: {detail['sourceUrl']}",
                ]
                if audio_entry:
                    l_md_lines.append(f"- **Audio**: {abs_url(audio_entry['path'])}")
                for v in videos:
                    prov = v.get("provider")
                    vid = v.get("id") or ""
                    if prov in ("mux", "wistia") and vid:
                        l_md_lines.append(f"- **Video Subtitles ({lang})**: {BASE_SITE_URL}/assets/subs/{prov}-{vid}.{lang}.vtt")

                body_md = html_to_markdown(body_html)
                if body_md:
                    l_md_lines.extend(["", body_md])

                for v in videos:
                    prov = v.get("provider")
                    vid = v.get("id") or ""
                    if prov in ("mux", "wistia") and vid:
                        sub_txt = load_subtitle_text(lang, f"{prov}-{vid}")
                        if sub_txt:
                            vtitle = v.get("title") or ltitle
                            l_md_lines.extend(["", f"## Video Transcript ({vtitle})", "", sub_txt])

                l_md_lines.append("")
                lesson_md_text = "\n".join(l_md_lines)
                (lesson_dir / "index.md").write_text(lesson_md_text, encoding="utf-8")
                llms_full_sections.extend(["---", "", lesson_md_text])

        # Write per-language llms.txt & llms-full.txt
        llms_txt_lines = [
            f"# {ui['siteTitle']} ({lang_label})",
            "",
            f"> {ui['catalogSubheading']}",
            "",
            f"- Full Markdown Compendium: [{lang}/llms-full.txt]({BASE_SITE_URL}/{lang}/llms-full.txt)",
            f"- Catalog HTML: {BASE_SITE_URL}/{lang}/",
            f"- Sitemap: {BASE_SITE_URL}/sitemap.xml",
            "",
        ]
        for a in areas:
            rows = llms_dir_by_area.get(a) or []
            if rows:
                llms_txt_lines.append(f"## {ui['areas'].get(a, a)}")
                llms_txt_lines.append("")
                llms_txt_lines.extend(rows)
                llms_txt_lines.append("")

        (lang_dir / "llms.txt").write_text("\n".join(llms_txt_lines), encoding="utf-8")
        (lang_dir / "llms-full.txt").write_text("\n".join(llms_full_sections) + "\n", encoding="utf-8")

        if lang == "en":
            root_en_directory_sections = llms_dir_by_area

    # Write root llms.txt and root llms-full.txt (English canonical compendium)
    root_llms_lines = [
        f"# {en_ui['siteTitle']}",
        "",
        f"> {en_ui['catalogSubheading']} Includes full lesson text, audio guides, and spoken video transcripts in English, Simplified Chinese, Traditional Chinese, Japanese, and Korean.",
        "",
        "## Language Indexes",
        "",
    ]
    for code, lbl in LANGS:
        root_llms_lines.append(
            f"- **{lbl}** (`{code}`): [{code}/llms.txt]({BASE_SITE_URL}/{code}/llms.txt) · [{code}/llms-full.txt]({BASE_SITE_URL}/{code}/llms-full.txt)"
        )
    root_llms_lines.append("")
    for a in ["AI Fluency", "Grok Bot", "Grok Build"]:
        rows = root_en_directory_sections.get(a) or []
        if rows:
            root_llms_lines.append(f"## {a} (English)")
            root_llms_lines.append("")
            root_llms_lines.extend(rows)
            root_llms_lines.append("")
    root_llms_lines.extend([
        "## Optional",
        "",
        f"- [XML Sitemap]({BASE_SITE_URL}/sitemap.xml)",
        f"- [Robots Policy]({BASE_SITE_URL}/robots.txt)",
        "",
    ])
    (DIST / "llms.txt").write_text("\n".join(root_llms_lines), encoding="utf-8")
    shutil.copy2(DIST / "en" / "llms-full.txt", DIST / "llms-full.txt")

    # Write multilingual sitemap.xml with <lastmod> and xhtml:link alternates
    url_nodes: list[str] = []
    for lang, _ in LANGS:
        for rel_path in canonical_paths_by_lang[lang]:
            loc_url = f"{BASE_SITE_URL}/{lang}{rel_path}"
            alt_lines = [
                f'    <xhtml:link rel="alternate" hreflang="{e(c)}" href="{BASE_SITE_URL}/{e(c)}{e(rel_path)}" />'
                for c, _ in LANGS
            ]
            alt_lines.append(
                f'    <xhtml:link rel="alternate" hreflang="x-default" href="{BASE_SITE_URL}/en{e(rel_path)}" />'
            )
            url_nodes.append(
                f"  <url>\n    <loc>{e(loc_url)}</loc>\n    <lastmod>{BUILD_DATE}</lastmod>\n"
                + "\n".join(alt_lines)
                + "\n  </url>"
            )

    (DIST / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
        '        xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        + "\n".join(url_nodes)
        + "\n</urlset>\n",
        encoding="utf-8",
    )
    print(f"Built dist/ with {len(url_nodes)} canonical sitemap URLs across {len(LANGS)} languages.")


if __name__ == "__main__":
    main()
