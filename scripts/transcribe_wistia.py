#!/usr/bin/env python3
"""Transcribe all 13 Wistia videos locally with mlx-whisper (Apple Silicon GPU)."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_NORM = ROOT / "data" / "normalized"
SUBS_EN = ROOT / "data" / "subtitles" / "en"
USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
DEFAULT_MODEL = str(Path.home() / ".cache" / "mlx-whisper-small-en-q4")
INITIAL_PROMPT = "Grok, Grok Bot, Grok Build, SpaceXSI, Cursor, Claude 4 Sonnet, Tailwind CSS, TypeScript, MCP, API, GitHub."


def atomic_write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def discover_wistia_videos() -> list[tuple[str, float]]:
    """Return [(wistia_id, durationSeconds)] sorted shortest-first."""
    items: dict[str, float] = {}
    for p in sorted((DATA_NORM / "lessons").rglob("*.meta.json")):
        m = json.loads(p.read_text("utf-8"))
        for v in m.get("videos") or []:
            if v.get("provider") == "wistia" and v.get("id"):
                wid = str(v["id"])
                dur = float(v.get("durationSeconds") or 0)
                if wid not in items or dur > items[wid]:
                    items[wid] = dur
    return sorted(items.items(), key=lambda x: x[1])


def pick_wistia_mp4(wid: str) -> tuple[str, float]:
    req = urllib.request.Request(
        f"https://fast.wistia.com/embed/medias/{wid}.json",
        headers={"User-Agent": USER_AGENT},
    )
    data = json.loads(urllib.request.urlopen(req, timeout=20).read().decode("utf-8"))
    media = data.get("media", {})
    dur = float(media.get("duration") or 0)
    assets = media.get("assets") or []
    mp4s = [
        a for a in assets
        if (a.get("ext") == "mp4" or "mp4" in str(a.get("type", "")).lower()) and a.get("url")
    ]
    if not mp4s:
        mp4s = [a for a in assets if a.get("url")]
    mp4s.sort(key=lambda a: int(a.get("size") or 9999999999))
    if not mp4s:
        raise RuntimeError(f"No downloadable video asset found for Wistia {wid}")
    url = mp4s[0]["url"].replace("http://", "https://")
    return url, dur


def prepare_wav(wid: str, work_dir: Path) -> tuple[Path, float]:
    mp4_url, dur = pick_wistia_mp4(wid)
    mp4_p = work_dir / f"{wid}.mp4"
    wav_p = work_dir / f"{wid}.wav"
    req = urllib.request.Request(mp4_url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=300) as resp, open(mp4_p, "wb") as fh:
        while True:
            chunk = resp.read(1024 * 256)
            if not chunk:
                break
            fh.write(chunk)
    ff = subprocess.run(
        ["ffmpeg", "-y", "-i", str(mp4_p), "-vn", "-ar", "16000", "-ac", "1", str(wav_p)],
        capture_output=True,
        text=True,
    )
    mp4_p.unlink(missing_ok=True)
    if ff.returncode != 0 or not wav_p.is_file():
        raise RuntimeError(f"ffmpeg wav extract failed for {wid}: {ff.stderr}")
    return wav_p, dur


def merge_segments(segments: list[dict], dur_cap: float) -> list[dict]:
    """Filter noise/hallucinations and merge segments into 4-9s sentence cues."""
    cleaned: list[tuple[float, float, str]] = []
    for seg in segments:
        st = max(0.0, float(seg.get("start", 0)))
        en = float(seg.get("end", st + 0.5))
        if dur_cap > 0:
            en = min(en, dur_cap)
        txt = re.sub(r"\s+", " ", str(seg.get("text", ""))).strip()
        if not txt or en <= st:
            continue
        no_speech = float(seg.get("no_speech_prob", 0.0) or 0.0)
        if no_speech > 0.72 and len(txt) < 25:
            continue
        if re.match(r'^[\[\(\{\"\'#*]+[^.!?\n]{0,12}$', txt):
            continue
        if len(cleaned) >= 2 and cleaned[-1][2] == txt and cleaned[-2][2] == txt:
            continue
        cleaned.append((st, en, txt))

    if not cleaned:
        return []

    merged: list[dict] = []
    cur_st, cur_en, cur_parts = cleaned[0][0], cleaned[0][1], [cleaned[0][2]]
    for st, en, txt in cleaned[1:]:
        cur_txt = " ".join(cur_parts)
        ends_sent = cur_txt.endswith((".", "?", "!"))
        should_split = (
            (en - cur_st) > 9.0
            or (st - cur_en) > 1.8
            or (ends_sent and (cur_en - cur_st) >= 3.5)
            or len(cur_txt) + len(txt) > 140
        )
        if should_split:
            merged.append({"start": round(cur_st, 2), "end": round(max(cur_en, cur_st + 0.5), 2), "text": cur_txt})
            cur_st, cur_en, cur_parts = st, en, [txt]
        else:
            cur_en = max(cur_en, en)
            cur_parts.append(txt)

    if cur_parts:
        merged.append({"start": round(cur_st, 2), "end": round(max(cur_en, cur_st + 0.5), 2), "text": " ".join(cur_parts)})

    for i in range(len(merged) - 1):
        if merged[i]["end"] > merged[i + 1]["start"]:
            merged[i]["end"] = merged[i + 1]["start"]
        if merged[i]["end"] <= merged[i]["start"]:
            merged[i]["end"] = round(merged[i]["start"] + 0.2, 2)
    return merged


def run_whisper_on_wav(wav_p: Path, dur: float, wid: str, model_repo: str) -> None:
    out_path = SUBS_EN / f"wistia-{wid}.json"
    raw_json_p = wav_p.with_suffix(".raw.json")
    py_code = (
        "import json, sys, mlx_whisper; "
        "res = mlx_whisper.transcribe(sys.argv[1], path_or_hf_repo=sys.argv[2], language='en', "
        "condition_on_previous_text=False, initial_prompt=sys.argv[3]); "
        "open(sys.argv[4], 'w', encoding='utf-8').write(json.dumps(res, ensure_ascii=False))"
    )
    asr = subprocess.run(
        [
            "uvx", "--python", "3.12", "--from", "mlx-whisper", "python3", "-c",
            py_code, str(wav_p), model_repo, INITIAL_PROMPT, str(raw_json_p),
        ],
        capture_output=True,
        text=True,
    )
    if asr.returncode != 0 or not raw_json_p.is_file():
        raise RuntimeError(f"mlx-whisper failed for {wid}:\n{asr.stdout}\n{asr.stderr}")

    raw_res = json.loads(raw_json_p.read_text("utf-8"))
    cues = merge_segments(raw_res.get("segments") or [], dur)
    if not cues:
        raise RuntimeError(f"Empty cues produced for wistia-{wid}")

    atomic_write_json(
        out_path,
        {
            "id": f"wistia-{wid}",
            "provider": "wistia",
            "videoId": wid,
            "durationSeconds": round(dur, 1),
            "model": model_repo,
            "cues": cues,
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--only", help="Only transcribe this Wistia ID")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    SUBS_EN.mkdir(parents=True, exist_ok=True)
    videos = discover_wistia_videos()
    if args.only:
        videos = [(wid, dur) for wid, dur in videos if wid == args.only]

    pending: list[tuple[str, float]] = []
    for wid, dur in videos:
        out_path = SUBS_EN / f"wistia-{wid}.json"
        if not args.force and out_path.is_file():
            try:
                ex = json.loads(out_path.read_text("utf-8"))
                if ex.get("cues"):
                    print(f"[skip] wistia-{wid} already has {len(ex['cues'])} cues", flush=True)
                    continue
            except Exception:
                pass
        pending.append((wid, dur))

    if not pending:
        print("All Wistia videos already transcribed.", flush=True)
        return

    with tempfile.TemporaryDirectory(prefix="groku_asr_queue_") as td:
        work_dir = Path(td)
        # Pipeline downloads (prefetch next 2 videos while GPU transcribes current one)
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as dl_pool:
            dl_futs = {wid: dl_pool.submit(prepare_wav, wid, work_dir) for wid, _ in pending[:2]}
            for idx, (wid, dur_est) in enumerate(pending):
                t0 = time.time()
                print(f"[{idx+1}/{len(pending)}] Preparing wistia-{wid} ({dur_est/60:.1f} min)...", flush=True)
                wav_p, dur = dl_futs[wid].result()
                # Queue next download ahead of time
                if idx + 2 < len(pending):
                    n_wid, _ = pending[idx + 2]
                    dl_futs[n_wid] = dl_pool.submit(prepare_wav, n_wid, work_dir)
                run_whisper_on_wav(wav_p, dur, wid, args.model)
                wav_p.unlink(missing_ok=True)
                raw_p = wav_p.with_suffix(".raw.json")
                raw_p.unlink(missing_ok=True)
                cnt = len(json.loads((SUBS_EN / f"wistia-{wid}.json").read_text("utf-8"))["cues"])
                print(f"[done] wistia-{wid}: {cnt} cues in {time.time() - t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
