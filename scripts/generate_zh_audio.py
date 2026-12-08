#!/usr/bin/env python3
"""Generate Simplified Chinese audio narration MP3s for all lessons with official audio."""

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
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_RAW = ROOT / "data" / "raw" / "courses"
DATA_ZH = ROOT / "data" / "translations" / "zh-CN" / "lessons"
AUDIO_OUT = ROOT / "site_assets" / "audio" / "zh-CN"
MANIFEST_PATH = ROOT / "data" / "audio" / "zh-CN" / "manifest.json"
VOICE = "zh-CN-XiaoxiaoNeural"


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


def html_to_narration_text(title: str, raw_html: str) -> str:
    txt = raw_html
    # Replace code blocks with short pause phrase so TTS doesn't read raw syntax
    txt = re.sub(r"<pre\b[^>]*>.*?</pre>", "\n。此处代码示例请查看页面正文。\n", txt, flags=re.S | re.I)
    txt = re.sub(r"<figure\b[^>]*>.*?</figure>", "\n", txt, flags=re.S | re.I)
    # Format custom prompt demo tags naturally
    txt = re.sub(r"<gb-user[^>]*>", "\n用户提问：", txt, flags=re.I)
    txt = re.sub(r"</gb-user>", "。\n", txt, flags=re.I)
    txt = re.sub(r"<gb-agent[^>]*>", "\nGrok Bot 回复：", txt, flags=re.I)
    txt = re.sub(r"</gb-agent>", "。\n", txt, flags=re.I)
    # Remove raw URLs in text
    txt = re.sub(r"https?://\S+", "", txt)
    # Add paragraph/heading pauses
    txt = re.sub(r"</(?:h[1-6]|p|li|tr|div|section|blockquote)>", "。\n", txt, flags=re.I)
    txt = re.sub(r"<br\s*/?>", "\n", txt, flags=re.I)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html_lib.unescape(txt)
    lines = []
    for line in txt.splitlines():
        line = re.sub(r"\s+", " ", line).strip()
        line = re.sub(r"[。\.]{2,}", "。", line)
        if line and line not in ("。", ".", ",", "，"):
            lines.append(line)
    body = "\n".join(lines)
    return f"{title}。\n\n{body}"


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


def synthesize_one(course_slug: str, lesson_slug: str, force: bool = False) -> tuple[str, dict]:
    key = f"{course_slug}/{lesson_slug}"
    fname = f"{course_slug}__{lesson_slug}.mp3"
    dest = AUDIO_OUT / fname
    if not force and dest.is_file() and dest.stat().st_size > 8000:
        dur = ffprobe_duration(dest)
        if dur > 2.0:
            return key, {
                "path": f"/assets/audio/zh-CN/{fname}",
                "durationSeconds": round(dur, 1),
                "sizeBytes": dest.stat().st_size,
                "voice": VOICE,
            }

    meta = json.loads((DATA_ZH / course_slug / f"{lesson_slug}.meta.json").read_text("utf-8"))
    raw_html = (DATA_ZH / course_slug / f"{lesson_slug}.html").read_text("utf-8")
    narration = html_to_narration_text(meta["title"], raw_html)

    with tempfile.TemporaryDirectory(prefix="groku_tts_") as td:
        td_p = Path(td)
        txt_p = td_p / "input.txt"
        raw_mp3 = td_p / "raw.mp3"
        txt_p.write_text(narration, encoding="utf-8")

        edge_bin = shutil.which("edge-tts") or str(Path.home() / ".local" / "bin" / "edge-tts")
        cmd_prefix = [edge_bin] if Path(edge_bin).is_file() else ["uvx", "--from", "edge-tts", "edge-tts"]
        for attempt in range(3):
            res = subprocess.run(
                cmd_prefix + [
                    "--voice", VOICE,
                    "--rate=+5%",
                    "--file", str(txt_p),
                    "--write-media", str(raw_mp3),
                ],
                capture_output=True,
                text=True,
            )
            if res.returncode == 0 and raw_mp3.is_file() and raw_mp3.stat().st_size > 4000:
                break
            if attempt == 2:
                raise RuntimeError(f"edge-tts failed for {key}: {res.stderr}")

        tmp_out = dest.with_name(dest.stem + ".tmp.mp3")
        ff = subprocess.run(
            ["ffmpeg", "-y", "-i", str(raw_mp3), "-ac", "1", "-ar", "24000", "-b:a", "32k", "-f", "mp3", str(tmp_out)],
            capture_output=True,
            text=True,
        )
        if ff.returncode != 0 or not tmp_out.is_file():
            err_msg = f"ffmpeg failed for {key}: {ff.stderr}"
            print(err_msg, file=sys.stderr, flush=True)
            raise RuntimeError(err_msg)
        os.replace(tmp_out, dest)

    dur = ffprobe_duration(dest)
    if dur <= 2.0:
        raise RuntimeError(f"Invalid audio duration for {key}: {dur}")
    return key, {
        "path": f"/assets/audio/zh-CN/{fname}",
        "durationSeconds": round(dur, 1),
        "sizeBytes": dest.stat().st_size,
        "voice": VOICE,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()

    AUDIO_OUT.mkdir(parents=True, exist_ok=True)
    pairs = discover_audio_lessons()
    print(f"Found {len(pairs)} lessons with source audio.")

    manifest: dict[str, dict] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        futs = {pool.submit(synthesize_one, cs, ls, args.force): (cs, ls) for cs, ls in pairs}
        for fut in concurrent.futures.as_completed(futs):
            key, info = fut.result()
            manifest[key] = info
            print(f"  OK {key}: {info['durationSeconds']}s ({info['sizeBytes']//1024} KB)", flush=True)

    ordered = {k: manifest[k] for k in sorted(manifest)}
    atomic_write_json(MANIFEST_PATH, {"voice": VOICE, "count": len(ordered), "items": ordered})
    total_mb = sum(v["sizeBytes"] for v in ordered.values()) / (1024 * 1024)
    total_min = sum(v["durationSeconds"] for v in ordered.values()) / 60
    print(f"Generated {len(ordered)} MP3s, total duration={total_min:.1f} min, size={total_mb:.2f} MB")


if __name__ == "__main__":
    main()
