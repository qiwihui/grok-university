#!/usr/bin/env python3
"""Extract fine-grained English subtitle cues for all Mux videos."""

from __future__ import annotations

import argparse
import concurrent.futures
import html as html_lib
import json
import os
import re
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_NORM = ROOT / "data" / "normalized"
SUBS_EN = ROOT / "data" / "subtitles" / "en"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"


def atomic_write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def fetch_text(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read().decode("utf-8", errors="replace")


def vtt_time_to_sec(ts: str) -> float:
    parts = ts.strip().replace(",", ".").split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return float(parts[0])


def parse_vtt_cues(vtt_text: str) -> list[tuple[float, float, str]]:
    cues: list[tuple[float, float, str]] = []
    lines = vtt_text.replace("\r\n", "\n").split("\n")
    ts_re = re.compile(
        r"(\d{1,2}:?\d{2}:\d{2}[.,]\d{3}|\d{1,2}:\d{2}[.,]\d{3})\s*-->\s*"
        r"(\d{1,2}:?\d{2}:\d{2}[.,]\d{3}|\d{1,2}:\d{2}[.,]\d{3})"
    )
    i = 0
    while i < len(lines):
        m = ts_re.search(lines[i])
        if m:
            st = vtt_time_to_sec(m.group(1))
            en = vtt_time_to_sec(m.group(2))
            i += 1
            parts = []
            while i < len(lines) and lines[i].strip():
                t = re.sub(r"<[^>]+>", "", lines[i]).strip()
                if t:
                    parts.append(t)
                i += 1
            txt = re.sub(r"\s+", " ", html_lib.unescape(" ".join(parts))).strip()
            if txt and en > st:
                cues.append((st, en, txt))
        else:
            i += 1
    return cues


def merge_cues(raw: list[tuple[float, float, str]], max_dur: float = 8.0, min_dur: float = 3.5) -> list[dict]:
    """Merge short fragmented VTT cues into readable 4-8s sentence cues."""
    if not raw:
        return []
    merged: list[dict] = []
    cur_st, cur_en, cur_parts = raw[0][0], raw[0][1], [raw[0][2]]

    for st, en, txt in raw[1:]:
        cur_txt = " ".join(cur_parts)
        ends_sent = cur_txt.endswith((".", "?", "!"))
        dur_if_add = en - cur_st
        gap = st - cur_en
        should_split = (
            dur_if_add > max_dur
            or gap > 1.8
            or (ends_sent and (cur_en - cur_st) >= min_dur)
            or len(cur_txt) + len(txt) > 130
        )
        if should_split:
            merged.append({"start": round(cur_st, 2), "end": round(max(cur_en, cur_st + 0.5), 2), "text": cur_txt})
            cur_st, cur_en, cur_parts = st, en, [txt]
        else:
            cur_en = max(cur_en, en)
            cur_parts.append(txt)

    if cur_parts:
        merged.append({"start": round(cur_st, 2), "end": round(max(cur_en, cur_st + 0.5), 2), "text": " ".join(cur_parts)})

    # Ensure strictly monotonic non-overlapping cues
    for idx in range(len(merged) - 1):
        if merged[idx]["end"] > merged[idx + 1]["start"]:
            merged[idx]["end"] = merged[idx + 1]["start"]
        if merged[idx]["end"] <= merged[idx]["start"]:
            merged[idx]["end"] = round(merged[idx]["start"] + 0.2, 2)
    return merged


def extract_one(mux_id: str, force: bool = False) -> tuple[str, int]:
    out_path = SUBS_EN / f"mux-{mux_id}.json"
    if not force and out_path.is_file():
        try:
            existing = json.loads(out_path.read_text("utf-8"))
            if existing.get("cues"):
                return mux_id, len(existing["cues"])
        except Exception:
            pass

    m3u8 = fetch_text(f"https://stream.mux.com/{mux_id}.m3u8")
    m = re.search(r'TYPE=SUBTITLES[^\n]+URI="([^"]+)"', m3u8)
    if not m:
        raise RuntimeError(f"No subtitle track found for Mux {mux_id}")
    sub_m3u8_url = urllib.parse.urljoin(f"https://stream.mux.com/{mux_id}.m3u8", m.group(1))
    sub_m3u8 = fetch_text(sub_m3u8_url)
    vtt_urls = [
        urllib.parse.urljoin(sub_m3u8_url, line.strip())
        for line in sub_m3u8.splitlines()
        if line.strip() and not line.startswith("#")
    ]

    raw_cues: list[tuple[float, float, str]] = []
    seen: set[tuple[int, str]] = set()
    for vurl in vtt_urls:
        for st, en, txt in parse_vtt_cues(fetch_text(vurl)):
            k = (round(st * 10), txt)
            if k not in seen:
                seen.add(k)
                raw_cues.append((st, en, txt))

    raw_cues.sort(key=lambda x: x[0])
    # Deduplicate consecutive identical texts
    deduped: list[tuple[float, float, str]] = []
    for st, en, txt in raw_cues:
        if deduped and deduped[-1][2] == txt and st - deduped[-1][1] < 1.0:
            deduped[-1] = (deduped[-1][0], max(deduped[-1][1], en), txt)
            continue
        deduped.append((st, en, txt))

    cues = merge_cues(deduped)
    atomic_write_json(
        out_path,
        {
            "id": f"mux-{mux_id}",
            "provider": "mux",
            "videoId": mux_id,
            "cues": cues,
        },
    )
    return mux_id, len(cues)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    SUBS_EN.mkdir(parents=True, exist_ok=True)
    mux_ids: list[str] = []
    for p in sorted((DATA_NORM / "lessons").rglob("*.meta.json")):
        m = json.loads(p.read_text("utf-8"))
        for v in m.get("videos") or []:
            if v.get("provider") == "mux" and v.get("id") not in mux_ids:
                mux_ids.append(v["id"])

    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(lambda mid: extract_one(mid, args.force), mux_ids))

    total_cues = sum(cnt for _, cnt in results)
    for mid, cnt in results:
        print(f"mux-{mid}: {cnt} cues")
    print(f"Total Mux videos: {len(results)}, total cues: {total_cues}")


if __name__ == "__main__":
    main()
