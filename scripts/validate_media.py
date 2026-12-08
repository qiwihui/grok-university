#!/usr/bin/env python3
"""Validate zh-CN audio narration MP3s and 25 video subtitle pairs, and compile VTT/JSON assets."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_NORM = ROOT / "data" / "normalized"
SUBS_EN = ROOT / "data" / "subtitles" / "en"
SUBS_ZH = ROOT / "data" / "subtitles" / "zh-CN"
AUDIO_DIR = ROOT / "site_assets" / "audio" / "zh-CN"
AUDIO_MANIFEST = ROOT / "data" / "audio" / "zh-CN" / "manifest.json"
SUBS_OUT = ROOT / "site_assets" / "subs"

ZH_RE = re.compile(r"[\u4e00-\u9fff]")


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def format_vtt_ts(sec: float) -> str:
    ms_total = max(0, int(round(sec * 1000)))
    h, rem = divmod(ms_total, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"


def build_vtt_text(cues: list[dict]) -> str:
    lines = ["WEBVTT", ""]
    for idx, c in enumerate(cues, 1):
        st = format_vtt_ts(float(c["start"]))
        en = format_vtt_ts(float(c["end"]))
        txt = str(c["text"]).replace("\r", " ").replace("\n", " ").strip()
        lines.append(f"{idx}")
        lines.append(f"{st} --> {en}")
        lines.append(txt)
        lines.append("")
    return "\n".join(lines)


def expected_video_keys() -> list[str]:
    keys: set[str] = set()
    for p in (DATA_NORM / "lessons").rglob("*.meta.json"):
        m = json.loads(p.read_text("utf-8"))
        for v in m.get("videos") or []:
            prov = v.get("provider")
            vid = v.get("id")
            if prov in ("mux", "wistia") and vid:
                keys.add(f"{prov}-{vid}")
    return sorted(keys)


def check_chunk_files(src_p: Path, dst_p: Path) -> list[str]:
    errs: list[str] = []
    if not src_p.is_file():
        return [f"missing src chunk {src_p}"]
    if not dst_p.is_file():
        return [f"missing dst chunk {dst_p}"]
    try:
        src_cues = json.loads(src_p.read_text("utf-8")).get("cues", [])
        dst_cues = json.loads(dst_p.read_text("utf-8")).get("cues", [])
    except Exception as exc:
        return [f"invalid chunk json ({exc})"]
    if len(src_cues) != len(dst_cues):
        return [f"cue count mismatch ({len(dst_cues)} != {len(src_cues)})"]
    zh_hits = 0
    for i, (sc, dc) in enumerate(zip(src_cues, dst_cues)):
        if float(sc["start"]) != float(dc.get("start", -1)) or float(sc["end"]) != float(dc.get("end", -1)):
            errs.append(f"cue[{i}] timestamp mismatch")
            break
        txt = str(dc.get("text", "")).strip()
        if not txt:
            errs.append(f"cue[{i}] empty translated text")
            break
        if ZH_RE.search(txt):
            zh_hits += 1
    if src_cues and zh_hits / len(src_cues) < 0.70:
        errs.append(f"low Chinese cue ratio ({zh_hits}/{len(src_cues)})")
    return errs


def check_sub_pair(vid_key: str) -> list[str]:
    en_p = SUBS_EN / f"{vid_key}.json"
    zh_p = SUBS_ZH / f"{vid_key}.json"
    return check_chunk_files(en_p, zh_p)


def check_audio_manifest() -> list[str]:
    errs: list[str] = []
    if not AUDIO_MANIFEST.is_file():
        return ["missing data/audio/zh-CN/manifest.json"]
    try:
        man = json.loads(AUDIO_MANIFEST.read_text("utf-8"))
    except Exception as exc:
        return [f"invalid audio manifest: {exc}"]
    items = man.get("items") or {}
    if len(items) < 59:
        errs.append(f"expected >= 59 audio items, got {len(items)}")
    total_bytes = 0
    for key, info in items.items():
        rel = info.get("path", "").lstrip("/")
        if not rel.startswith("assets/audio/zh-CN/"):
            errs.append(f"audio {key}: unexpected path {rel}")
            continue
        fname = rel.split("/")[-1]
        fp = AUDIO_DIR / fname
        if not fp.is_file():
            errs.append(f"audio {key}: missing file {fp}")
            continue
        sz = fp.stat().st_size
        total_bytes += sz
        if sz < 10000:
            errs.append(f"audio {key}: file too small ({sz} bytes)")
        if float(info.get("durationSeconds", 0)) <= 2.0:
            errs.append(f"audio {key}: invalid duration {info.get('durationSeconds')}")
    if total_bytes > 180 * 1024 * 1024:
        errs.append(f"audio total exceeds 180 MB ({total_bytes / (1024*1024):.1f} MB)")
    return errs


def compile_vtt_and_json() -> int:
    SUBS_OUT.mkdir(parents=True, exist_ok=True)
    keys = expected_video_keys()
    built = 0
    for vk in keys:
        en_p = SUBS_EN / f"{vk}.json"
        zh_p = SUBS_ZH / f"{vk}.json"
        if not en_p.is_file() or not zh_p.is_file():
            continue
        en_cues = json.loads(en_p.read_text("utf-8"))["cues"]
        zh_cues = json.loads(zh_p.read_text("utf-8"))["cues"]
        atomic_write_text(SUBS_OUT / f"{vk}.en.vtt", build_vtt_text(en_cues))
        atomic_write_text(SUBS_OUT / f"{vk}.zh-CN.vtt", build_vtt_text(zh_cues))
        compact = [
            [round(float(z["start"]), 2), round(float(z["end"]), 2), z["text"], e["text"]]
            for z, e in zip(zh_cues, en_cues)
        ]
        atomic_write_text(SUBS_OUT / f"{vk}.json", json.dumps(compact, ensure_ascii=False, separators=(",", ":")))
        built += 1
    return built


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-sub", metavar="VID_KEY")
    parser.add_argument("--check-chunk", nargs=2, metavar=("SRC", "DST"))
    parser.add_argument("--build-vtt", action="store_true")
    args = parser.parse_args()

    if args.check_chunk:
        errs = check_chunk_files(Path(args.check_chunk[0]), Path(args.check_chunk[1]))
        if errs:
            print("\n".join(errs))
            return 1
        return 0

    if args.check_sub:
        errs = check_sub_pair(args.check_sub)
        if errs:
            print("\n".join(errs))
            return 1
        return 0

    if args.build_vtt:
        n = compile_vtt_and_json()
        print(f"Compiled VTT + sync JSON for {n} videos into {SUBS_OUT}")
        return 0

    errs = check_audio_manifest()
    keys = expected_video_keys()
    for vk in keys:
        sub_errs = check_sub_pair(vk)
        errs.extend([f"[{vk}] {e}" for e in sub_errs])
        if not (SUBS_OUT / f"{vk}.zh-CN.vtt").is_file() or not (SUBS_OUT / f"{vk}.en.vtt").is_file() or not (SUBS_OUT / f"{vk}.json").is_file():
            errs.append(f"[{vk}] missing compiled VTT/JSON in site_assets/subs/")

    print(f"Validated zh-CN audio + {len(keys)} video subtitle sets. Errors: {len(errs)}")
    for e in errs[:30]:
        print(" -", e)
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
