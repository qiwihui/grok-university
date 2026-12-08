#!/usr/bin/env python3
"""Validate multilingual audio narration MP3s and 25 video subtitle sets, and compile VTT/JSON assets."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_NORM = ROOT / "data" / "normalized"
SUBS_DIR = ROOT / "data" / "subtitles"
SUBS_EN = SUBS_DIR / "en"
SUBS_OUT = ROOT / "site_assets" / "subs"

ALL_LANGS = ["en", "zh-CN", "zh-TW", "ja", "ko"]
TARGET_SUB_LANGS = ["zh-CN", "zh-TW", "ja", "ko"]

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
JA_KANA_RE = re.compile(r"[\u3040-\u30ff]")
JA_ANY_RE = re.compile(r"[\u3040-\u30ff\u4e00-\u9fff]")
KO_RE = re.compile(r"[\uac00-\ud7af]")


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
    for idx, c in enumerate(cues):
        st_sec = float(c["start"])
        en_sec = float(c["end"])
        if idx + 1 < len(cues):
            next_st = float(cues[idx + 1]["start"])
            if en_sec >= next_st and next_st - st_sec > 0.05:
                en_sec = next_st - 0.005
        st = format_vtt_ts(st_sec)
        en = format_vtt_ts(en_sec)
        txt = str(c["text"]).replace("\r", " ").replace("\n", " ").strip()
        lines.append(f"{idx + 1}")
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


def check_chunk_files(lang: str, src_p: Path, dst_p: Path) -> list[str]:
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

    n = len(src_cues)
    zh_hits = 0
    ja_any_hits = 0
    ja_kana_hits = 0
    ko_hits = 0

    for i, (sc, dc) in enumerate(zip(src_cues, dst_cues)):
        if float(sc["start"]) != float(dc.get("start", -1)) or float(sc["end"]) != float(dc.get("end", -1)):
            errs.append(f"cue[{i}] timestamp mismatch")
            break
        txt = str(dc.get("text", "")).strip()
        if not txt:
            errs.append(f"cue[{i}] empty translated text")
            break
        if CJK_RE.search(txt):
            zh_hits += 1
        if JA_ANY_RE.search(txt):
            ja_any_hits += 1
        if JA_KANA_RE.search(txt):
            ja_kana_hits += 1
        if KO_RE.search(txt):
            ko_hits += 1

    if n > 0 and not errs:
        if lang in ("zh-CN", "zh-TW"):
            if zh_hits / n < 0.70:
                errs.append(f"[{lang}] low Chinese cue ratio ({zh_hits}/{n})")
        elif lang == "ja":
            if ja_any_hits / n < 0.70 or ja_kana_hits / n < 0.50:
                errs.append(f"[ja] low Japanese script ratio (any={ja_any_hits}/{n}, kana={ja_kana_hits}/{n})")
        elif lang == "ko":
            if ko_hits / n < 0.65:
                errs.append(f"[ko] low Hangul cue ratio ({ko_hits}/{n})")
    return errs


def check_sub_pair(lang: str, vid_key: str) -> list[str]:
    en_p = SUBS_EN / f"{vid_key}.json"
    if lang == "en":
        if not en_p.is_file():
            return [f"missing {en_p}"]
        try:
            cues = json.loads(en_p.read_text("utf-8")).get("cues", [])
        except Exception as exc:
            return [f"invalid json ({exc})"]
        if not cues:
            return ["empty English cues"]
        return []
    tr_p = SUBS_DIR / lang / f"{vid_key}.json"
    return check_chunk_files(lang, en_p, tr_p)


def check_audio_manifest(lang: str) -> tuple[list[str], int]:
    errs: list[str] = []
    manifest_p = ROOT / "data" / "audio" / lang / "manifest.json"
    audio_dir = ROOT / "site_assets" / "audio" / lang
    if not manifest_p.is_file():
        return [f"[{lang}] missing data/audio/{lang}/manifest.json"], 0
    try:
        man = json.loads(manifest_p.read_text("utf-8"))
    except Exception as exc:
        return [f"[{lang}] invalid audio manifest: {exc}"], 0
    items = man.get("items") or {}
    if len(items) < 59:
        errs.append(f"[{lang}] expected >= 59 audio items, got {len(items)}")
    total_bytes = 0
    expected_prefix = f"assets/audio/{lang}/"
    for key, info in items.items():
        rel = info.get("path", "").lstrip("/")
        if not rel.startswith(expected_prefix):
            errs.append(f"[{lang}] audio {key}: unexpected path {rel}")
            continue
        fname = rel.split("/")[-1]
        fp = audio_dir / fname
        if not fp.is_file():
            errs.append(f"[{lang}] audio {key}: missing file {fp}")
            continue
        sz = fp.stat().st_size
        total_bytes += sz
        if sz < 10000:
            errs.append(f"[{lang}] audio {key}: file too small ({sz} bytes)")
        if float(info.get("durationSeconds", 0)) <= 2.0:
            errs.append(f"[{lang}] audio {key}: invalid duration {info.get('durationSeconds')}")
    return errs, total_bytes


def compile_vtt_and_json() -> tuple[int, int]:
    SUBS_OUT.mkdir(parents=True, exist_ok=True)
    keys = expected_video_keys()
    # Remove legacy {vid_key}.json files without a language suffix
    for old_jf in SUBS_OUT.glob("*.json"):
        if not any(old_jf.name.endswith(f".{lang}.json") for lang in ALL_LANGS):
            old_jf.unlink()

    built_vtt = 0
    built_json = 0
    for vk in keys:
        en_p = SUBS_EN / f"{vk}.json"
        if not en_p.is_file():
            continue
        en_cues = json.loads(en_p.read_text("utf-8"))["cues"]
        atomic_write_text(SUBS_OUT / f"{vk}.en.vtt", build_vtt_text(en_cues))
        built_vtt += 1
        en_compact = [[round(float(c["start"]), 2), round(float(c["end"]), 2), c["text"]] for c in en_cues]
        atomic_write_text(SUBS_OUT / f"{vk}.en.json", json.dumps(en_compact, ensure_ascii=False, separators=(",", ":")))
        built_json += 1

        for lang in TARGET_SUB_LANGS:
            tr_p = SUBS_DIR / lang / f"{vk}.json"
            if not tr_p.is_file():
                continue
            tr_cues = json.loads(tr_p.read_text("utf-8"))["cues"]
            atomic_write_text(SUBS_OUT / f"{vk}.{lang}.vtt", build_vtt_text(tr_cues))
            built_vtt += 1
            compact = [
                [round(float(t["start"]), 2), round(float(t["end"]), 2), t["text"], e["text"]]
                for t, e in zip(tr_cues, en_cues)
            ]
            atomic_write_text(SUBS_OUT / f"{vk}.{lang}.json", json.dumps(compact, ensure_ascii=False, separators=(",", ":")))
            built_json += 1
    return built_vtt, built_json


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-sub", nargs=2, metavar=("LANG", "VID_KEY"))
    parser.add_argument("--check-chunk", nargs=3, metavar=("LANG", "SRC", "DST"))
    parser.add_argument("--build-vtt", action="store_true")
    parser.add_argument("--subs-only", action="store_true", help="Validate subtitle files without checking audio")
    args = parser.parse_args()

    if args.check_chunk:
        lang, src, dst = args.check_chunk
        errs = check_chunk_files(lang, Path(src), Path(dst))
        if errs:
            print("\n".join(errs))
            return 1
        return 0

    if args.check_sub:
        lang, vk = args.check_sub
        errs = check_sub_pair(lang, vk)
        if errs:
            print("\n".join(errs))
            return 1
        return 0

    if args.build_vtt:
        v_cnt, j_cnt = compile_vtt_and_json()
        print(f"Compiled {v_cnt} VTT and {j_cnt} sync JSON files into {SUBS_OUT}")
        return 0

    errs: list[str] = []
    if not args.subs_only:
        total_audio_bytes = 0
        for lang in ALL_LANGS:
            a_errs, a_bytes = check_audio_manifest(lang)
            errs.extend(a_errs)
            total_audio_bytes += a_bytes
        if total_audio_bytes > 450 * 1024 * 1024:
            errs.append(f"combined audio exceeds 450 MB ({total_audio_bytes / (1024*1024):.1f} MB)")

    keys = expected_video_keys()
    for vk in keys:
        for lang in ALL_LANGS:
            sub_errs = check_sub_pair(lang, vk)
            errs.extend([f"[{lang}/{vk}] {e}" for e in sub_errs])
            if not (SUBS_OUT / f"{vk}.{lang}.vtt").is_file() or not (SUBS_OUT / f"{vk}.{lang}.json").is_file():
                errs.append(f"[{lang}/{vk}] missing compiled VTT/JSON in site_assets/subs/")

    scope = f"{len(ALL_LANGS)} langs subtitles" if args.subs_only else f"{len(ALL_LANGS)} langs audio + {len(keys)}x{len(ALL_LANGS)} video subtitle sets"
    print(f"Validated {scope}. Errors: {len(errs)}")
    for e in errs[:30]:
        print(" -", e)
    return 0 if not errs else 1


if __name__ == "__main__":
    sys.exit(main())
