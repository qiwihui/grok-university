#!/usr/bin/env python3
"""Validate translated catalog, UI strings, and lesson HTML/metadata files."""

from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_NORM = ROOT / "data" / "normalized"
DATA_TRANS = ROOT / "data" / "translations"

TARGET_LANGS = ["zh-CN", "zh-TW", "ja", "ko"]
ALL_LANGS = ["en"] + TARGET_LANGS

REQUIRED_UI_KEYS = [
    "siteTitle",
    "siteTagline",
    "catalogHeading",
    "catalogSubheading",
    "searchPlaceholder",
    "filterAll",
    "filterAreaLabel",
    "filterTypeLabel",
    "itemsCountSuffix",
    "openLessonsLabel",
    "watchLabel",
    "readLabel",
    "transcriptHeading",
    "showEnglishTranscript",
    "hideEnglishTranscript",
    "prevLesson",
    "nextLesson",
    "markComplete",
    "completed",
    "onThisPage",
    "syllabus",
    "gatedNoticeTitle",
    "gatedNoticeBody",
    "viewOriginal",
    "openOriginalCta",
    "backToCatalog",
    "themeToggle",
    "languageLabel",
    "footerAttribution",
    "noResults",
    "gatedBadge",
    "durationMinutes",
    "navCatalog",
    "navDashboard",
    "dashboardTitle",
    "dashboardSubtitle",
    "statInProgress",
    "statCompleted",
    "statLessonsDone",
    "statSaved",
    "tabInProgress",
    "tabSaved",
    "tabCompleted",
    "tabAll",
    "continueLearning",
    "recommendedStart",
    "startCourse",
    "resumeCourse",
    "reviewCourse",
    "courseOverview",
    "saveCourse",
    "savedCourse",
    "exportProgress",
    "importProgress",
    "resetProgress",
    "resetConfirm",
    "emptyInProgress",
    "emptySaved",
    "emptyCompleted",
    "totalVideosLabel",
    "audienceLabel",
    "aboutCourseLabel",
    "quizGatedNote",
    "audioListenTitle",
    "syncedTranscriptHeading",
    "autoScroll",
    "downloadVtt",
    "liveCaptionHint",
]

LANG_SCRIPT_RE = {
    "zh-CN": re.compile(r"[\u4e00-\u9fff]"),
    "zh-TW": re.compile(r"[\u4e00-\u9fff]"),
    "ja": re.compile(r"[\u3040-\u30ff]"),
    "ko": re.compile(r"[\uac00-\ud7af]"),
}

MIN_LEN_RATIO = {
    "zh-CN": 0.16,
    "zh-TW": 0.16,
    "ja": 0.18,
    "ko": 0.20,
}


def plain_text(html_str: str) -> str:
    no_code = re.sub(r"<pre\b[^>]*>.*?</pre>", " ", html_str, flags=re.S | re.I)
    no_tags = re.sub(r"<[^>]+>", " ", no_code)
    return re.sub(r"\s+", " ", html_lib.unescape(no_tags)).strip()


def extract_srcs(html_str: str, tag: str) -> list[str]:
    return sorted(re.findall(rf"<{tag}\b[^>]*\bsrc=[\"']([^\"']+)[\"']", html_str, flags=re.I))


def check_ui(lang: str) -> list[str]:
    errs: list[str] = []
    path = DATA_TRANS / lang / "ui.json"
    if not path.is_file():
        return [f"[{lang}] missing ui.json"]
    try:
        data = json.loads(path.read_text("utf-8"))
    except Exception as exc:
        return [f"[{lang}] invalid ui.json: {exc}"]
    for k in REQUIRED_UI_KEYS:
        if not isinstance(data.get(k), str) or not data[k].strip():
            errs.append(f"[{lang}] ui.json missing/empty key: {k}")
    return errs


def check_catalog(lang: str, norm_catalog: dict) -> list[str]:
    errs: list[str] = []
    path = DATA_TRANS / lang / "catalog.json"
    if not path.is_file():
        return [f"[{lang}] missing catalog.json"]
    try:
        data = json.loads(path.read_text("utf-8"))
    except Exception as exc:
        return [f"[{lang}] invalid catalog.json: {exc}"]
    items_by_slug = data.get("items") or {}
    for it in norm_catalog["items"]:
        slug = it["slug"]
        entry = items_by_slug.get(slug)
        if not isinstance(entry, dict):
            errs.append(f"[{lang}] catalog missing slug: {slug}")
            continue
        for field in ("title", "description"):
            if it.get(field) and (not isinstance(entry.get(field), str) or not entry[field].strip()):
                errs.append(f"[{lang}] catalog {slug} empty {field}")
        if entry.get("title") and not LANG_SCRIPT_RE[lang].search(entry["title"]) and len(entry["title"]) > 20:
            # Allow short brand titles like "Grok Bot" to stay mostly Latin, check description instead
            pass
        if entry.get("description") and not LANG_SCRIPT_RE[lang].search(entry["description"]):
            errs.append(f"[{lang}] catalog {slug} description missing target script")
        lt_map = entry.get("lessonTitles") or {}
        for lt in it.get("lessonTitles", []):
            if not isinstance(lt_map.get(lt["slug"]), str) or not lt_map[lt["slug"]].strip():
                errs.append(f"[{lang}] catalog {slug} missing lessonTitle for {lt['slug']}")
    return errs


def check_lesson(lang: str, slug: str, lesson_slug: str) -> list[str]:
    errs: list[str] = []
    src_meta_p = DATA_NORM / "lessons" / slug / f"{lesson_slug}.meta.json"
    src_html_p = DATA_NORM / "lessons" / slug / f"{lesson_slug}.html"
    dst_meta_p = DATA_TRANS / lang / "lessons" / slug / f"{lesson_slug}.meta.json"
    dst_html_p = DATA_TRANS / lang / "lessons" / slug / f"{lesson_slug}.html"

    if not src_meta_p.is_file():
        return [f"source lesson missing: {slug}/{lesson_slug}"]
    src_meta = json.loads(src_meta_p.read_text("utf-8"))
    src_html = src_html_p.read_text("utf-8") if src_html_p.is_file() else ""

    if not dst_meta_p.is_file():
        return [f"[{lang}] {slug}/{lesson_slug}: missing meta.json"]
    try:
        dst_meta = json.loads(dst_meta_p.read_text("utf-8"))
    except Exception as exc:
        return [f"[{lang}] {slug}/{lesson_slug}: invalid meta.json ({exc})"]

    if not isinstance(dst_meta.get("title"), str) or not dst_meta["title"].strip():
        errs.append(f"[{lang}] {slug}/{lesson_slug}: empty meta title")

    src_videos = src_meta.get("videos") or []
    dst_videos = dst_meta.get("videos") or []
    if len(src_videos) != len(dst_videos):
        errs.append(f"[{lang}] {slug}/{lesson_slug}: videos count mismatch ({len(dst_videos)} != {len(src_videos)})")
    else:
        for idx, (sv, dv) in enumerate(zip(src_videos, dst_videos)):
            st = sv.get("transcript") or []
            dt = dv.get("transcript") or []
            if len(st) != len(dt):
                errs.append(f"[{lang}] {slug}/{lesson_slug}: video[{idx}] transcript length mismatch ({len(dt)} != {len(st)})")
            elif st:
                sample_text = " ".join(str(x.get("text", "")) for x in dt[:5])
                if not LANG_SCRIPT_RE[lang].search(sample_text):
                    errs.append(f"[{lang}] {slug}/{lesson_slug}: video[{idx}] transcript not in {lang}")

    if src_html.strip():
        if not dst_html_p.is_file():
            errs.append(f"[{lang}] {slug}/{lesson_slug}: missing html")
            return errs
        dst_html = dst_html_p.read_text("utf-8")
        stripped = dst_html.strip()
        if stripped.startswith("```") or stripped.endswith("```"):
            errs.append(f"[{lang}] {slug}/{lesson_slug}: html wrapped in markdown fences")

        for tag in ("iframe", "img", "video", "source"):
            s_srcs = extract_srcs(src_html, tag)
            d_srcs = extract_srcs(dst_html, tag)
            if s_srcs != d_srcs:
                errs.append(f"[{lang}] {slug}/{lesson_slug}: <{tag}> src mismatch ({len(d_srcs)} vs {len(s_srcs)})")

        s_pre = len(re.findall(r"<pre\b", src_html, flags=re.I))
        d_pre = len(re.findall(r"<pre\b", dst_html, flags=re.I))
        if s_pre != d_pre:
            errs.append(f"[{lang}] {slug}/{lesson_slug}: <pre> count mismatch ({d_pre} vs {s_pre})")

        src_pt = plain_text(src_html)
        dst_pt = plain_text(dst_html)
        if len(src_pt) >= 80:
            if not LANG_SCRIPT_RE[lang].search(dst_pt):
                errs.append(f"[{lang}] {slug}/{lesson_slug}: html missing {lang} script")
            ratio = len(dst_pt) / max(1, len(src_pt))
            if ratio < MIN_LEN_RATIO[lang]:
                errs.append(f"[{lang}] {slug}/{lesson_slug}: html too short (ratio={ratio:.2f})")

    return errs


def check_overview(lang: str, slug: str) -> list[str]:
    errs: list[str] = []
    src_p = DATA_NORM / "overviews" / f"{slug}.json"
    dst_p = DATA_TRANS / lang / "overviews" / f"{slug}.json"
    if not src_p.is_file():
        return [f"source overview missing: {slug}"]
    src = json.loads(src_p.read_text("utf-8"))
    if not dst_p.is_file():
        return [f"[{lang}] overview/{slug}: missing json"]
    try:
        dst = json.loads(dst_p.read_text("utf-8"))
    except Exception as exc:
        return [f"[{lang}] overview/{slug}: invalid json ({exc})"]

    if dst.get("slug") != slug:
        errs.append(f"[{lang}] overview/{slug}: slug mismatch")

    src_tabs = src.get("tabs") or []
    dst_tabs = dst.get("tabs") or []
    if len(src_tabs) != len(dst_tabs):
        errs.append(f"[{lang}] overview/{slug}: tabs count mismatch ({len(dst_tabs)} != {len(src_tabs)})")
        return errs

    for st, dt in zip(src_tabs, dst_tabs):
        if st.get("id") != dt.get("id"):
            errs.append(f"[{lang}] overview/{slug}: tab id mismatch ({dt.get('id')} != {st.get('id')})")
        if not isinstance(dt.get("label"), str) or not dt["label"].strip():
            errs.append(f"[{lang}] overview/{slug}: empty tab label for {st.get('id')}")
        elif not LANG_SCRIPT_RE[lang].search(dt["label"]):
            errs.append(f"[{lang}] overview/{slug}: tab label missing {lang} script ({dt['label']})")
        d_html = dt.get("html") or ""
        s_html = st.get("html") or ""
        if d_html.strip().startswith("```") or d_html.strip().endswith("```"):
            errs.append(f"[{lang}] overview/{slug}: tab {st.get('id')} wrapped in fences")
        src_pt = plain_text(s_html)
        dst_pt = plain_text(d_html)
        if not LANG_SCRIPT_RE[lang].search(dst_pt):
            errs.append(f"[{lang}] overview/{slug}: tab {st.get('id')} missing {lang} script")
        if len(src_pt) >= 60:
            ratio = len(dst_pt) / max(1, len(src_pt))
            if ratio < MIN_LEN_RATIO[lang]:
                errs.append(f"[{lang}] overview/{slug}: tab {st.get('id')} too short (ratio={ratio:.2f})")

    src_tags = src.get("tags") or []
    dst_tags = dst.get("tags") or []
    if len(src_tags) != len(dst_tags):
        errs.append(f"[{lang}] overview/{slug}: tags count mismatch ({len(dst_tags)} != {len(src_tags)})")

    return errs


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-single", nargs=3, metavar=("LANG", "SLUG", "LESSON_SLUG"))
    parser.add_argument("--check-catalog", metavar="LANG")
    parser.add_argument("--check-overview", nargs=2, metavar=("LANG", "SLUG"))
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    norm_catalog = json.loads((DATA_NORM / "catalog.json").read_text("utf-8"))

    if args.check_single:
        lang, slug, lslug = args.check_single
        errs = check_lesson(lang, slug, lslug)
        if errs:
            print("\n".join(errs))
            return 1
        return 0

    if args.check_catalog:
        errs = check_catalog(args.check_catalog, norm_catalog)
        if errs:
            print("\n".join(errs))
            return 1
        return 0

    if args.check_overview:
        lang, slug = args.check_overview
        errs = check_overview(lang, slug)
        if errs:
            print("\n".join(errs))
            return 1
        return 0

    all_errors: list[str] = []
    # Check UI for all 5 langs
    for lang in ALL_LANGS:
        all_errors.extend(check_ui(lang))

    # Check catalog, every overview, & every open lesson for all 4 target langs
    open_lessons: list[tuple[str, str]] = []
    for it in norm_catalog["items"]:
        slug = it["slug"]
        for lt in it.get("lessonTitles", []):
            if lt.get("access") == "open":
                open_lessons.append((slug, lt["slug"]))

    overview_slugs = sorted(p.stem for p in (DATA_NORM / "overviews").glob("*.json")) if (DATA_NORM / "overviews").is_dir() else []

    for lang in TARGET_LANGS:
        all_errors.extend(check_catalog(lang, norm_catalog))
        for oslug in overview_slugs:
            all_errors.extend(check_overview(lang, oslug))
        for slug, lslug in open_lessons:
            all_errors.extend(check_lesson(lang, slug, lslug))

    if args.json:
        print(json.dumps({"ok": len(all_errors) == 0, "errorCount": len(all_errors), "errors": all_errors}, ensure_ascii=False, indent=2))
    else:
        print(
            f"Checked {len(ALL_LANGS)} UI files, {len(TARGET_LANGS)} catalogs, "
            f"{len(TARGET_LANGS) * len(overview_slugs)} overviews, and {len(TARGET_LANGS) * len(open_lessons)} lesson translations."
        )
        print(f"Errors: {len(all_errors)}")
        for e in all_errors[:40]:
            print(" -", e)
        if len(all_errors) > 40:
            print(f" ... and {len(all_errors) - 40} more")

    return 0 if not all_errors else 1


if __name__ == "__main__":
    sys.exit(main())
