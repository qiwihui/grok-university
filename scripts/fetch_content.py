#!/usr/bin/env python3
"""Idempotent fetcher & normalizer for learn.grok.com/catalog."""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import html as html_lib
import json
import mimetypes
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

BASE_URL = "https://learn.grok.com"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"

ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = ROOT / "data" / "raw"
DATA_NORM = ROOT / "data" / "normalized"
IMG_DIR = ROOT / "site_assets" / "img"


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def atomic_write_text(path: Path, text: str) -> None:
    atomic_write_bytes(path, text.encode("utf-8"))


def atomic_write_json(path: Path, obj: object) -> None:
    atomic_write_text(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def strip_user_state(obj: object) -> object:
    if isinstance(obj, dict):
        return {k: strip_user_state(v) for k, v in obj.items() if not k.startswith("currentUser")}
    if isinstance(obj, list):
        return [strip_user_state(v) for v in obj]
    return obj


def fetch_bytes(url: str, cookie: str | None = None, accept: str = "*/*", timeout: int = 25) -> tuple[bytes, str]:
    headers = {"User-Agent": USER_AGENT, "Accept": accept}
    if cookie and url.startswith(BASE_URL):
        headers["Cookie"] = cookie
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ct = resp.headers.get("content-type", "")
        return resp.read(), ct


def fetch_json(url: str, cookie: str | None = None) -> dict:
    raw, _ = fetch_bytes(url, cookie=cookie, accept="application/json")
    return json.loads(raw.decode("utf-8"))


def clean_text(raw: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(raw or "")).strip()


def vtt_time_to_seconds(ts: str) -> float:
    parts = ts.strip().replace(",", ".").split(":")
    if len(parts) == 3:
        h, m, s = parts
        return int(h) * 3600 + int(m) * 60 + float(s)
    if len(parts) == 2:
        m, s = parts
        return int(m) * 60 + float(s)
    return float(parts[0])


def format_mmss(sec: float) -> str:
    total = max(0, int(sec))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    if h > 0:
        return f"{h:d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def parse_vtt_cues(vtt_text: str) -> list[tuple[float, float, str]]:
    cues: list[tuple[float, float, str]] = []
    lines = vtt_text.replace("\r\n", "\n").split("\n")
    i = 0
    ts_re = re.compile(r"(\d{1,2}:?\d{2}:\d{2}[.,]\d{3}|\d{1,2}:\d{2}[.,]\d{3})\s*-->\s*(\d{1,2}:?\d{2}:\d{2}[.,]\d{3}|\d{1,2}:\d{2}[.,]\d{3})")
    while i < len(lines):
        m = ts_re.search(lines[i])
        if m:
            start = vtt_time_to_seconds(m.group(1))
            end = vtt_time_to_seconds(m.group(2))
            i += 1
            text_lines = []
            while i < len(lines) and lines[i].strip():
                t = re.sub(r"<[^>]+>", "", lines[i]).strip()
                if t:
                    text_lines.append(t)
                i += 1
            txt = clean_text(" ".join(text_lines))
            if txt:
                cues.append((start, end, txt))
        else:
            i += 1
    return cues


def extract_mux_transcript(playback_id: str) -> list[dict[str, str]]:
    m3u8_raw, _ = fetch_bytes(f"https://stream.mux.com/{playback_id}.m3u8")
    m3u8 = m3u8_raw.decode("utf-8", errors="replace")
    sub_match = re.search(r'TYPE=SUBTITLES[^\n]+URI="([^"]+)"', m3u8)
    if not sub_match:
        return []
    sub_m3u8_url = urllib.parse.urljoin(f"https://stream.mux.com/{playback_id}.m3u8", sub_match.group(1))
    sub_m3u8_raw, _ = fetch_bytes(sub_m3u8_url)
    sub_m3u8 = sub_m3u8_raw.decode("utf-8", errors="replace")
    vtt_urls = [
        urllib.parse.urljoin(sub_m3u8_url, line.strip())
        for line in sub_m3u8.splitlines()
        if line.strip() and not line.startswith("#")
    ]
    all_cues: list[tuple[float, float, str]] = []
    seen_keys: set[tuple[int, str]] = set()
    for vurl in vtt_urls:
        vtt_raw, _ = fetch_bytes(vurl)
        for st, en, txt in parse_vtt_cues(vtt_raw.decode("utf-8", errors="replace")):
            key = (round(st * 10), txt)
            if key not in seen_keys:
                seen_keys.add(key)
                all_cues.append((st, en, txt))

    all_cues.sort(key=lambda x: x[0])
    # Deduplicate adjacent identical text
    deduped: list[tuple[float, str]] = []
    for st, _en, txt in all_cues:
        if deduped and deduped[-1][1] == txt:
            continue
        deduped.append((st, txt))

    # Group into ~20-second readable paragraphs
    paragraphs: list[dict[str, str]] = []
    buf_start: float | None = None
    buf_texts: list[str] = []
    for st, txt in deduped:
        if buf_start is None:
            buf_start = st
            buf_texts = [txt]
        elif st - buf_start >= 20.0 and (buf_texts[-1].endswith((".", "?", "!")) or st - buf_start >= 28.0):
            paragraphs.append({"start": format_mmss(buf_start), "text": " ".join(buf_texts)})
            buf_start = st
            buf_texts = [txt]
        else:
            buf_texts.append(txt)
    if buf_start is not None and buf_texts:
        paragraphs.append({"start": format_mmss(buf_start), "text": " ".join(buf_texts)})
    return paragraphs


def fetch_wistia_meta(asset_id: str) -> dict:
    data = fetch_json(f"https://fast.wistia.com/embed/medias/{asset_id}.json")
    media = data.get("media", {})
    thumb = None
    for a in media.get("assets", []):
        if a.get("type") == "StillImageFile" and a.get("url"):
            thumb = a["url"].replace("http://", "https://")
            break
    return {
        "provider": "wistia",
        "id": asset_id,
        "title": media.get("name") or "",
        "durationSeconds": round(float(media.get("duration") or 0), 1),
        "embedUrl": f"https://fast.wistia.net/embed/iframe/{asset_id}?seo=true&videoFoam=true",
        "thumbnailUrl": thumb,
        "transcript": [],
    }


def guess_ext(url: str, content_type: str) -> str:
    path = urllib.parse.urlparse(url).path.lower()
    for ext in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg", ".avif"):
        if path.endswith(ext):
            return ".jpg" if ext == ".jpeg" else ext
    ct = content_type.split(";")[0].strip().lower()
    if ct:
        guessed = mimetypes.guess_extension(ct)
        if guessed in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"):
            return ".jpg" if guessed == ".jpeg" else guessed
    return ".png"


def download_image(url: str) -> tuple[str, str | None]:
    h = hashlib.sha256(url.encode("utf-8")).hexdigest()[:12]
    existing = list(IMG_DIR.glob(f"{h}.*"))
    for p in existing:
        if p.is_file() and p.stat().st_size > 0 and not p.name.endswith(".tmp"):
            return url, f"/assets/img/{p.name}"
    try:
        raw, ct = fetch_bytes(url, accept="image/*,*/*;q=0.8", timeout=25)
        if not raw:
            return url, None
        ext = guess_ext(url, ct)
        dest = IMG_DIR / f"{h}{ext}"
        atomic_write_bytes(dest, raw)
        return url, f"/assets/img/{dest.name}"
    except Exception as exc:
        print(f"[warn] image download failed: {url} ({exc})", file=sys.stderr)
        return url, None


def extract_media_from_html(body: str) -> tuple[list[str], list[str], list[str]]:
    mux_ids: list[str] = []
    for m in re.findall(r"https?://player\.mux\.com/([A-Za-z0-9_-]+)", body):
        if m not in mux_ids:
            mux_ids.append(m)
    mp4_urls: list[str] = []
    for m in re.findall(r'https?://[^"\'\s<>]+\.mp4(?:\?[^"\'\s<>]*)?', body):
        if m not in mp4_urls:
            mp4_urls.append(m)
    img_urls: list[str] = []
    for m in re.findall(r'<img[^>]+src=["\']([^"\']+)["\']', body):
        if m.startswith("http") and m not in img_urls:
            img_urls.append(m)
    return mux_ids, mp4_urls, img_urls


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cookie", default=os.environ.get("GROK_LEARN_COOKIE", ""), help="Optional session cookie for gated items")
    parser.add_argument("--overviews-only", action="store_true", help="Only fetch/enrich courseGroups overviews and tags without overwriting raw courses/catalog")
    args = parser.parse_args()
    cookie = args.cookie.strip() or None

    IMG_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_RAW / "courses").mkdir(parents=True, exist_ok=True)
    (DATA_RAW / "course_groups").mkdir(parents=True, exist_ok=True)
    (DATA_NORM / "items").mkdir(parents=True, exist_ok=True)
    (DATA_NORM / "lessons").mkdir(parents=True, exist_ok=True)
    (DATA_NORM / "overviews").mkdir(parents=True, exist_ok=True)

    if args.overviews_only:
        norm_cat = json.loads((DATA_NORM / "catalog.json").read_text("utf-8"))
        slugs = [it["slug"] for it in norm_cat["items"]]

        def fetch_cg(slug: str) -> tuple[str, dict]:
            data = fetch_json(f"{BASE_URL}/learn/courseGroups?slug={urllib.parse.quote(slug)}", cookie=cookie)
            atomic_write_json(DATA_RAW / "course_groups" / f"{slug}.json", strip_user_state(data))
            return slug, data

        raw_cgs: dict[str, dict] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            for slug, data in pool.map(fetch_cg, slugs):
                raw_cgs[slug] = data

        # Collect and download any new images found inside courseTabs
        extra_imgs: set[str] = set()
        for data in raw_cgs.values():
            for t in data.get("courseTabs") or []:
                _, _, imgs = extract_media_from_html(t.get("body") or "")
                extra_imgs.update(imgs)
        img_map: dict[str, str] = {}
        if extra_imgs:
            with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
                for orig, local in pool.map(download_image, sorted(extra_imgs)):
                    if local:
                        img_map[orig] = local

        overviews_written = 0
        total_tabs = 0
        for slug in slugs:
            cg_data = raw_cgs[slug]
            tabs_by_id = {t["id"]: t for t in (cg_data.get("courseTabs") or []) if t.get("id")}
            tab_order = ((cg_data.get("tabsBlocks") or [{}])[0].get("tabs")) or list(tabs_by_id.keys())
            overview_tabs = []
            for tid in tab_order:
                t = tabs_by_id.get(tid)
                if not t:
                    continue
                body = t.get("body") or ""
                for orig, local in img_map.items():
                    body = body.replace(orig, local)
                if body.strip():
                    overview_tabs.append({"id": tid, "label": t.get("label") or tid, "html": body})
            tags = [t.get("label") for t in (cg_data.get("tags") or []) if t.get("label")]

            item_path = DATA_NORM / "items" / f"{slug}.json"
            item_doc = json.loads(item_path.read_text("utf-8"))
            item_doc["overviewTabs"] = overview_tabs
            item_doc["tags"] = tags
            atomic_write_json(item_path, item_doc)

            if overview_tabs:
                atomic_write_json(
                    DATA_NORM / "overviews" / f"{slug}.json",
                    {"slug": slug, "tags": tags, "tabs": overview_tabs},
                )
                overviews_written += 1
                total_tabs += len(overview_tabs)

        print(json.dumps({
            "overviews_written": overviews_written,
            "total_tabs": total_tabs,
            "extra_images": len(img_map),
            "catalog_stats": norm_cat["stats"],
        }, indent=2))
        return

    # 1. Fetch catalog pages
    raw_pages = []
    all_content_items = []
    page = 1
    while True:
        p = fetch_json(f"{BASE_URL}/learn/browse?page={page}", cookie=cookie)
        raw_pages.append(p)
        items = p.get("contentItems", [])
        all_content_items.extend(items)
        meta = p.get("meta") or {}
        if not meta.get("hasMore") or not items or page >= 20:
            break
        page += 1
    atomic_write_json(DATA_RAW / "catalog.json", strip_user_state({"pages": raw_pages, "contentItems": all_content_items}))

    # Deduplicate by slug preserving catalog order
    seen_slugs: set[str] = set()
    catalog_items = []
    for it in all_content_items:
        slug = it.get("slug")
        if slug and slug not in seen_slugs:
            seen_slugs.add(slug)
            catalog_items.append(it)

    # 2. Fetch raw course/article JSON concurrently
    def fetch_course(slug: str) -> tuple[str, dict]:
        data = fetch_json(f"{BASE_URL}/learn/courses?slug={urllib.parse.quote(slug)}&clientSlug=", cookie=cookie)
        atomic_write_json(DATA_RAW / "courses" / f"{slug}.json", strip_user_state(data))
        return slug, data

    raw_courses: dict[str, dict] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        for slug, data in pool.map(fetch_course, [it["slug"] for it in catalog_items]):
            raw_courses[slug] = data

    # 3. Collect all media IDs & image URLs
    all_img_urls: set[str] = set()
    all_mux_ids: set[str] = set()
    all_wistia_ids: set[str] = set()

    for it in catalog_items:
        slug = it["slug"]
        if it.get("asset"):
            all_img_urls.add(it["asset"])
        rc = raw_courses[slug]
        for cg in rc.get("courseGroups", []):
            if cg.get("asset"):
                all_img_urls.add(cg["asset"])
            if cg.get("detailAsset"):
                all_img_urls.add(cg["detailAsset"])
        for a in rc.get("articles", []):
            for lang in a.get("languages") or []:
                b = lang.get("body") or ""
                m_ids, _, imgs = extract_media_from_html(b)
                all_mux_ids.update(m_ids)
                all_img_urls.update(imgs)
        for t in rc.get("texts", []):
            b = t.get("body") or ""
            m_ids, _, imgs = extract_media_from_html(b)
            all_mux_ids.update(m_ids)
            all_img_urls.update(imgs)
        for v in rc.get("videos", []):
            if v.get("assetType") == "wistia" and v.get("asset"):
                all_wistia_ids.add(str(v["asset"]))

    # 4. Fetch Mux transcripts, Wistia metadata, and local images concurrently
    mux_cache: dict[str, list[dict[str, str]]] = {}
    wistia_cache: dict[str, dict] = {}
    img_map: dict[str, str] = {}

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        mux_futs = {pool.submit(extract_mux_transcript, mid): mid for mid in sorted(all_mux_ids)}
        wistia_futs = {pool.submit(fetch_wistia_meta, wid): wid for wid in sorted(all_wistia_ids)}
        img_futs = {pool.submit(download_image, u): u for u in sorted(all_img_urls)}

        for fut in concurrent.futures.as_completed(mux_futs):
            mid = mux_futs[fut]
            try:
                mux_cache[mid] = fut.result()
            except Exception as exc:
                print(f"[warn] mux transcript failed for {mid}: {exc}", file=sys.stderr)
                mux_cache[mid] = []

        for fut in concurrent.futures.as_completed(wistia_futs):
            wid = wistia_futs[fut]
            try:
                wistia_cache[wid] = fut.result()
            except Exception as exc:
                print(f"[warn] wistia metadata failed for {wid}: {exc}", file=sys.stderr)
                wistia_cache[wid] = {
                    "provider": "wistia",
                    "id": wid,
                    "title": "",
                    "durationSeconds": 0,
                    "embedUrl": f"https://fast.wistia.net/embed/iframe/{wid}?seo=true&videoFoam=true",
                    "thumbnailUrl": None,
                    "transcript": [],
                }

        for fut in concurrent.futures.as_completed(img_futs):
            orig, local = fut.result()
            if local:
                img_map[orig] = local

    def rewrite_imgs(html_str: str) -> str:
        for orig, local in img_map.items():
            html_str = html_str.replace(orig, local)
        return html_str

    # 5. Normalize all 21 items + lessons
    normalized_catalog = []
    stats = {
        "total_items": 0,
        "public_items": 0,
        "gated_items": 0,
        "open_lessons": 0,
        "gated_lessons": 0,
        "mux_videos": len(mux_cache),
        "mux_with_transcript": sum(1 for v in mux_cache.values() if v),
        "wistia_videos": len(wistia_cache),
        "images_downloaded": len(img_map),
        "images_total": len(all_img_urls),
    }

    for it in catalog_items:
        slug = it["slug"]
        kind = it.get("kind") or "courseGroup"
        content_type = it.get("contentTypeLabel") or it.get("contentType") or "eLearning"
        rc = raw_courses[slug]
        course = rc.get("course") or {}
        cg = (rc.get("courseGroups") or [{}])[0]

        product_area_raw = (cg.get("customFields") or {}).get("product-area")
        if isinstance(product_area_raw, list):
            product_area = product_area_raw[0] if product_area_raw else "General"
        else:
            product_area = product_area_raw or "General"

        source_url = (
            f"{BASE_URL}/learn/article/{slug}" if kind == "article" else f"{BASE_URL}/courses/{slug}"
        )
        cover_orig = cg.get("asset") or it.get("asset") or ""
        detail_orig = cg.get("detailAsset") or ""
        cover_local = img_map.get(cover_orig, cover_orig)
        detail_local = img_map.get(detail_orig, detail_orig) if detail_orig else cover_local

        sections_by_id = {s["id"]: s for s in rc.get("sections", [])}
        lessons_by_id = {l["id"]: l for l in rc.get("lessons", [])}
        texts_by_id = {t["id"]: t for t in rc.get("texts", [])}
        videos_by_id = {v["id"]: v for v in rc.get("videos", [])}

        normalized_lessons = []

        if kind == "article" and rc.get("articles"):
            art = rc["articles"][0]
            body = ""
            for lang_entry in art.get("languages") or []:
                if lang_entry.get("body"):
                    body = lang_entry["body"]
                    break
            body = rewrite_imgs(body)
            m_ids, mp4s, _ = extract_media_from_html(body)
            videos = [
                {
                    "provider": "mux",
                    "id": mid,
                    "embedUrl": f"https://player.mux.com/{mid}?accent-color=%23EB5600",
                    "transcript": mux_cache.get(mid, []),
                }
                for mid in m_ids
            ] + [{"provider": "mp4", "id": u, "embedUrl": u, "transcript": []} for u in mp4s]

            lesson_slug = "main"
            lesson_obj = {
                "slug": lesson_slug,
                "title": art.get("title") or it.get("title") or slug,
                "access": "open" if body.strip() else "gated",
                "type": "article",
                "videos": videos,
                "hasHtml": bool(body.strip()),
            }
            normalized_lessons.append(lesson_obj)
            if lesson_obj["access"] == "open":
                stats["open_lessons"] += 1
                lesson_dir = DATA_NORM / "lessons" / slug
                lesson_dir.mkdir(parents=True, exist_ok=True)
                atomic_write_text(lesson_dir / f"{lesson_slug}.html", body)
                atomic_write_json(
                    lesson_dir / f"{lesson_slug}.meta.json",
                    {
                        "courseSlug": slug,
                        "lessonSlug": lesson_slug,
                        "title": lesson_obj["title"],
                        "type": lesson_obj["type"],
                        "videos": videos,
                    },
                )
            else:
                stats["gated_lessons"] += 1
        else:
            section_ids = course.get("sections") or list(sections_by_id.keys())
            ordered_lesson_ids: list[str] = []
            for sid in section_ids:
                sec = sections_by_id.get(sid)
                if sec:
                    ordered_lesson_ids.extend(sec.get("lessons") or [])
            if not ordered_lesson_ids:
                ordered_lesson_ids = [l["id"] for l in rc.get("lessons", [])]

            for lid in ordered_lesson_ids:
                l = lessons_by_id.get(lid)
                if not l:
                    continue
                lslug = l.get("slug") or lid
                ltitle = l.get("title") or lslug
                topics = l.get("topics") or []

                html_parts: list[str] = []
                videos: list[dict] = []
                ltype = "text"

                for top in topics:
                    tid = top.get("id")
                    ttype = top.get("type")
                    if ttype == "text" and tid in texts_by_id:
                        t_obj = texts_by_id[tid]
                        raw_b = rewrite_imgs(t_obj.get("body") or "")
                        if raw_b.strip():
                            html_parts.append(raw_b)
                        m_ids, mp4s, _ = extract_media_from_html(raw_b)
                        for mid in m_ids:
                            videos.append(
                                {
                                    "provider": "mux",
                                    "id": mid,
                                    "embedUrl": f"https://player.mux.com/{mid}?accent-color=%23EB5600",
                                    "transcript": mux_cache.get(mid, []),
                                }
                            )
                        for u in mp4s:
                            videos.append({"provider": "mp4", "id": u, "embedUrl": u, "transcript": []})
                    elif ttype == "video" and tid in videos_by_id:
                        ltype = "video"
                        v_obj = videos_by_id[tid]
                        if v_obj.get("assetType") == "wistia" and v_obj.get("asset"):
                            wid = str(v_obj["asset"])
                            wmeta = dict(wistia_cache.get(wid, {}))
                            wmeta.setdefault("provider", "wistia")
                            wmeta.setdefault("id", wid)
                            videos.append(wmeta)
                        if v_obj.get("body"):
                            html_parts.append(rewrite_imgs(v_obj["body"]))

                combined_html = "\n".join(html_parts)
                is_open = bool(combined_html.strip() or videos)
                access = "open" if is_open else "gated"

                lesson_obj = {
                    "slug": lslug,
                    "title": ltitle,
                    "access": access,
                    "type": "gated" if not is_open else ("video" if ltype == "video" and not combined_html.strip() else ltype),
                    "videos": videos,
                    "hasHtml": bool(combined_html.strip()),
                }
                normalized_lessons.append(lesson_obj)

                if is_open:
                    stats["open_lessons"] += 1
                    lesson_dir = DATA_NORM / "lessons" / slug
                    lesson_dir.mkdir(parents=True, exist_ok=True)
                    atomic_write_text(lesson_dir / f"{lslug}.html", combined_html)
                    atomic_write_json(
                        lesson_dir / f"{lslug}.meta.json",
                        {
                            "courseSlug": slug,
                            "lessonSlug": lslug,
                            "title": ltitle,
                            "type": lesson_obj["type"],
                            "videos": videos,
                        },
                    )
                else:
                    stats["gated_lessons"] += 1

        open_count = sum(1 for l in normalized_lessons if l["access"] == "open")
        gated_count = sum(1 for l in normalized_lessons if l["access"] != "open")
        is_public = open_count > 0

        stats["total_items"] += 1
        if is_public:
            stats["public_items"] += 1
        else:
            stats["gated_items"] += 1

        desc = cg.get("description") or it.get("description") or cg.get("metaDescription") or ""
        item_doc = {
            "slug": slug,
            "title": cg.get("title") or it.get("title") or slug,
            "description": desc,
            "metaDescription": cg.get("metaDescription") or desc,
            "kind": kind,
            "contentType": content_type,
            "productArea": product_area,
            "coverImage": cover_local,
            "detailImage": detail_local,
            "sourceUrl": source_url,
            "isPublic": is_public,
            "openLessonCount": open_count,
            "gatedLessonCount": gated_count,
            "lessons": normalized_lessons,
        }
        atomic_write_json(DATA_NORM / "items" / f"{slug}.json", item_doc)
        normalized_catalog.append(
            {
                "slug": slug,
                "title": item_doc["title"],
                "description": item_doc["description"],
                "kind": kind,
                "contentType": content_type,
                "productArea": product_area,
                "coverImage": cover_local,
                "sourceUrl": source_url,
                "isPublic": is_public,
                "openLessonCount": open_count,
                "gatedLessonCount": gated_count,
                "lessonTitles": [{"slug": l["slug"], "title": l["title"], "access": l["access"]} for l in normalized_lessons],
            }
        )

    atomic_write_json(DATA_NORM / "catalog.json", {"stats": stats, "items": normalized_catalog})
    print(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
