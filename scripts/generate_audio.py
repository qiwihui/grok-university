#!/usr/bin/env python3
"""Generate multilingual audio narration MP3s for all lessons with official audio."""

from __future__ import annotations

import argparse
import concurrent.futures
import html as html_lib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = ROOT / "data" / "raw" / "courses"
DATA_NORM = ROOT / "data" / "normalized" / "lessons"
DATA_TRANS = ROOT / "data" / "translations"

LANG_CONFIG = {
    "en": {
        "voice": "en-US-AvaNeural",
        "bitrate": "24k",
        "source_dir": DATA_NORM,
        "code_placeholder": ". See the page for the code example.",
        "user_prefix": "\nUser prompt: ",
        "agent_prefix": "\nGrok Bot response: ",
        "sep": ".",
    },
    "zh-CN": {
        "voice": "zh-CN-XiaoxiaoNeural",
        "bitrate": "32k",
        "source_dir": DATA_TRANS / "zh-CN" / "lessons",
        "code_placeholder": "\n。此处代码示例请查看页面正文。\n",
        "user_prefix": "\n用户提问：",
        "agent_prefix": "\nGrok Bot 回复：",
        "sep": "。",
    },
    "zh-TW": {
        "voice": "zh-TW-HsiaoChenNeural",
        "bitrate": "24k",
        "source_dir": DATA_TRANS / "zh-TW" / "lessons",
        "code_placeholder": "\n。此處程式碼範例請查看頁面正文。\n",
        "user_prefix": "\n使用者提問：",
        "agent_prefix": "\nGrok Bot 回覆：",
        "sep": "。",
    },
    "ja": {
        "voice": "ja-JP-NanamiNeural",
        "bitrate": "24k",
        "source_dir": DATA_TRANS / "ja" / "lessons",
        "code_placeholder": "\n。コード例はページ本文をご覧ください。\n",
        "user_prefix": "\nユーザーのプロンプト：",
        "agent_prefix": "\nGrok Bot の応答：",
        "sep": "。",
    },
    "ko": {
        "voice": "ko-KR-SunHiNeural",
        "bitrate": "24k",
        "source_dir": DATA_TRANS / "ko" / "lessons",
        "code_placeholder": "\n. 코드 예시는 페이지 본문을 참고하세요.\n",
        "user_prefix": "\n사용자 프롬프트: ",
        "agent_prefix": "\nGrok Bot 응답: ",
        "sep": ".",
    },
}


def atomic_write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def discover_audio_lessons() -> list[tuple[str, str]]:
    """Return sorted [(course_slug, lesson_slug)] for all lessons having source audio."""
    pairs: set[tuple[str, str]] = set()
    for p in sorted(DATA_RAW.glob("*.json")):
        slug = p.stem
        d = json.loads(p.read_text("utf-8"))
        lmap = {l["id"]: l.get("slug") or l["id"] for l in d.get("lessons") or []}
        for t in d.get("texts") or []:
            if t.get("accessibilityAudioAsset") or t.get("audioAsset"):
                lslug = lmap.get(t.get("lesson"))
                if lslug:
                    pairs.add((slug, lslug))
        for a in d.get("articles") or []:
            has_art_audio = bool(a.get("accessibilityAudioAsset") or a.get("audioAsset"))
            for lang in a.get("languages") or []:
                b = lang.get("body") or ""
                if lang.get("audioAsset") or lang.get("accessibilityAudioAsset") or ".mp3" in b or "<audio" in b.lower():
                    has_art_audio = True
            if has_art_audio:
                pairs.add((slug, "main"))
    return sorted(pairs)


def html_to_narration_text(title: str, raw_html: str, cfg: dict) -> str:
    sep = cfg["sep"]
    txt = raw_html
    txt = re.sub(r"<pre\b[^>]*>.*?</pre>", cfg["code_placeholder"], txt, flags=re.S | re.I)
    txt = re.sub(r"<figure\b[^>]*>.*?</figure>", "\n", txt, flags=re.S | re.I)
    txt = re.sub(r"<gb-user[^>]*>", cfg["user_prefix"], txt, flags=re.I)
    txt = re.sub(r"</gb-user>", f"{sep}\n", txt, flags=re.I)
    txt = re.sub(r"<gb-agent[^>]*>", cfg["agent_prefix"], txt, flags=re.I)
    txt = re.sub(r"</gb-agent>", f"{sep}\n", txt, flags=re.I)
    txt = re.sub(r"https?://\S+", "", txt)
    txt = re.sub(r"</(?:h[1-6]|p|li|tr|div|section|blockquote)>", f"{sep}\n", txt, flags=re.I)
    txt = re.sub(r"<br\s*/?>", "\n", txt, flags=re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html_lib.unescape(txt)
    lines = []
    for line in txt.splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        line = re.sub(r"[。\.]{2,}", sep, line)
        if line and line not in ("。", ".", ",", "，", "、"):
            lines.append(line)
    body = "\n".join(lines)
    return f"{title}{sep}\n\n{body}"


def ffprobe_duration(path: Path) -> float:
    p = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True,
        text=True,
    )
    if p.returncode != 0 or not p.stdout.strip():
        return 0.0
    try:
        return float(p.stdout.strip())
    except ValueError:
        return 0.0


def synthesize_one(lang: str, course_slug: str, lesson_slug: str, force: bool = False) -> tuple[str, dict]:
    cfg = LANG_CONFIG[lang]
    voice = cfg["voice"]
    bitrate = cfg["bitrate"]
    src_dir = cfg["source_dir"]
    audio_out = ROOT / "site_assets" / "audio" / lang

    key = f"{course_slug}/{lesson_slug}"
    fname = f"{course_slug}__{lesson_slug}.mp3"
    dest = audio_out / fname
    if not force and dest.is_file() and dest.stat().st_size > 8000:
        dur = ffprobe_duration(dest)
        if dur > 2.0:
            return key, {
                "path": f"/assets/audio/{lang}/{fname}",
                "durationSeconds": round(dur, 1),
                "sizeBytes": dest.stat().st_size,
                "voice": voice,
            }

    meta = json.loads((src_dir / course_slug / f"{lesson_slug}.meta.json").read_text("utf-8"))
    raw_html = (src_dir / course_slug / f"{lesson_slug}.html").read_text("utf-8")
    narration = html_to_narration_text(meta["title"], raw_html, cfg)

    with tempfile.TemporaryDirectory(prefix=f"groku_tts_{lang}_") as td:
        td_p = Path(td)
        txt_p = td_p / "input.txt"
        raw_mp3 = td_p / "raw.mp3"
        txt_p.write_text(narration, encoding="utf-8")

        edge_bin = shutil.which("edge-tts") or str(Path.home() / ".local" / "bin" / "edge-tts")
        cmd_prefix = [edge_bin] if Path(edge_bin).is_file() else ["uvx", "--from", "edge-tts", "edge-tts"]
        for attempt in range(4):
            res = subprocess.run(
                cmd_prefix + [
                    "--voice", voice,
                    "--rate=+5%",
                    "--file", str(txt_p),
                    "--write-media", str(raw_mp3),
                ],
                capture_output=True,
                text=True,
            )
            if res.returncode == 0 and raw_mp3.is_file() and raw_mp3.stat().st_size > 4000:
                break
            if attempt == 3:
                raise RuntimeError(f"edge-tts failed for [{lang}] {key}: {res.stderr}")
            time.sleep(1.5 * (attempt + 1))

        tmp_out = dest.with_name(dest.stem + ".tmp.mp3")
        ff = subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw_mp3), "-ac", "1", "-ar", "24000", "-b:a", bitrate, "-f", "mp3", str(tmp_out)],
            capture_output=True,
            text=True,
        )
        if ff.returncode != 0 or not tmp_out.is_file():
            err_msg = f"ffmpeg failed for [{lang}] {key}: {ff.stderr}"
            print(err_msg, file=sys.stderr, flush=True)
            raise RuntimeError(err_msg)
        os.replace(tmp_out, dest)

    dur = ffprobe_duration(dest)
    if dur <= 2.0:
        raise RuntimeError(f"Invalid audio duration for [{lang}] {key}: {dur}")
    return key, {
        "path": f"/assets/audio/{lang}/{fname}",
        "durationSeconds": round(dur, 1),
        "sizeBytes": dest.stat().st_size,
        "voice": voice,
    }


def generate_for_lang(lang: str, pairs: list[tuple[str, str]], workers: int, force: bool) -> None:
    cfg = LANG_CONFIG[lang]
    audio_out = ROOT / "site_assets" / "audio" / lang
    manifest_path = ROOT / "data" / "audio" / lang / "manifest.json"
    audio_out.mkdir(parents=True, exist_ok=True)

    manifest: dict[str, dict] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futs = {pool.submit(synthesize_one, lang, cs, ls, force): (cs, ls) for cs, ls in pairs}
        for fut in concurrent.futures.as_completed(futs):
            key, info = fut.result()
            manifest[key] = info
            print(f"  OK [{lang}] {key}: {info['durationSeconds']}s ({info['sizeBytes']//1024} KB)", flush=True)

    ordered = {k: manifest[k] for k in sorted(manifest)}
    atomic_write_json(manifest_path, {"voice": cfg["voice"], "count": len(ordered), "items": ordered})
    total_mb = sum(v["sizeBytes"] for v in ordered.values()) / (1024 * 1024)
    total_min = sum(v["durationSeconds"] for v in ordered.values()) / 60
    print(f"[{lang}] Generated {len(ordered)} MP3s, total duration={total_min:.1f} min, size={total_mb:.2f} MB", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--lang", default="all", help="Comma-separated language codes or 'all'")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    langs = list(LANG_CONFIG.keys()) if args.lang == "all" else [x.strip() for x in args.lang.split(",") if x.strip()]
    for l in langs:
        if l not in LANG_CONFIG:
            raise SystemExit(f"Unsupported language: {l}")

    pairs = discover_audio_lessons()
    print(f"Found {len(pairs)} lessons with source audio; languages={langs}", flush=True)
    for lang in langs:
        generate_for_lang(lang, pairs, args.workers, args.force)


if __name__ == "__main__":
    main()
