"""Parallel workflow to translate all 25 video English subtitle JSONs into zh-CN and compile WebVTT."""

import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(WORKSPACES[0]) if WORKSPACES else Path.cwd()
SUBS_EN = ROOT / "data" / "subtitles" / "en"
SUBS_ZH = ROOT / "data" / "subtitles" / "zh-CN"
TMP_CHUNKS = ROOT / "data" / "subtitles" / "tmp_chunks"
VALIDATOR = ROOT / "scripts" / "validate_media.py"
CHUNK_SIZE = 90


def atomic_write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def check_sub(vid_key: str) -> bool:
    p = subprocess.run(["python3", str(VALIDATOR), "--check-sub", vid_key], cwd=str(ROOT), capture_output=True)
    return p.returncode == 0


def check_chunk(src_p: Path, dst_p: Path) -> tuple[bool, str]:
    p = subprocess.run(["python3", str(VALIDATOR), "--check-chunk", str(src_p), str(dst_p)], cwd=str(ROOT), capture_output=True, text=True)
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def build_chunk_prompt(vid_key: str, src_p: Path, dst_p: Path, extra_err: str = "") -> str:
    err_note = f"\nPrevious validation error(s) to fix:\n{extra_err}\n" if extra_err else ""
    return f"""Translate the video subtitle cues in `{src_p}` from English into natural, concise Simplified Chinese (简体中文) subtitles and write to `{dst_p}`.
{err_note}
Strict rules:
1. Read `{src_p}` before writing.
2. Output valid JSON with exact structure:
   {{
     "cues": [
       {{"start": <same number>, "end": <same number>, "text": "<Simplified Chinese subtitle>"}},
       ...
     ]
   }}
3. Preserve the EXACT count of cues and the EXACT `start` and `end` numbers for every single cue.
4. Translate naturally for video viewers (spoken tone, crisp phrasing, proper Chinese punctuation). Keep technical product/tool names intact (`Grok`, `Grok Bot`, `Grok Build`, `SpaceXSI`, `Cursor`, `MCP`, `API`, `CLI`, `PR`, `GitHub`, `Stripe`, `Slack`).
5. NEVER skip cues or wrap JSON in markdown code fences. Write directly with `write_file` (Overwrite: true).
6. Run `python3 {VALIDATOR} --check-chunk {src_p} {dst_p}` via `run_command` and confirm exit code 0 before calling `finish` with `{{"ok": true}}`."""


async def run_safe(prompt: str, role: str) -> dict:
    for attempt in range(2):
        try:
            res = await agent(
                prompt,
                schema={"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]},
                role=role,
                model="flash",
                type_name="self",
            )
            return {"ok": bool(res and res.get("ok"))}
        except Exception:
            if attempt == 1:
                return {"ok": False}
    return {"ok": False}


phase("Prepare Subtitle Chunks")
en_files = sorted(SUBS_EN.glob("*.json"))
pending_videos = []
chunk_jobs = []  # (vid_key, chunk_idx, src_p, dst_p)

for ef in en_files:
    vk = ef.stem
    if check_sub(vk):
        continue
    data = json.loads(ef.read_text("utf-8"))
    cues = data.get("cues") or []
    pending_videos.append((vk, data, len(range(0, len(cues), CHUNK_SIZE))))
    for c_idx, start_i in enumerate(range(0, len(cues), CHUNK_SIZE)):
        src_c = TMP_CHUNKS / f"{vk}__c{c_idx:03d}.en.json"
        dst_c = TMP_CHUNKS / f"{vk}__c{c_idx:03d}.zh-CN.json"
        if not src_c.is_file():
            atomic_write_json(src_c, {"cues": cues[start_i : start_i + CHUNK_SIZE]})
        if not check_chunk(src_c, dst_c)[0]:
            chunk_jobs.append((vk, c_idx, src_c, dst_c))

log(f"Videos needing subtitle translation: {len(pending_videos)}, chunk jobs: {len(chunk_jobs)}")

WAVE = 12
for i in range(0, len(chunk_jobs), WAVE):
    wave = chunk_jobs[i : i + WAVE]
    phase(f"Wave {i // WAVE + 1}/{(len(chunk_jobs) + WAVE - 1) // WAVE}")
    await parallel(
        wave,
        lambda j: run_safe(build_chunk_prompt(j[0], j[2], j[3]), f"Sub {j[0]} #{j[1]}"),
    )

phase("Validate & Retry Failed Chunks")
retries = []
for vk, _c_idx, src_c, dst_c in chunk_jobs:
    ok, err = check_chunk(src_c, dst_c)
    if not ok:
        retries.append((vk, _c_idx, src_c, dst_c, err))

log(f"Chunk retries needed: {len(retries)}")
for i in range(0, len(retries), WAVE):
    r_wave = retries[i : i + WAVE]
    await parallel(
        r_wave,
        lambda j: run_safe(build_chunk_prompt(j[0], j[2], j[3], j[4]), f"Retry {j[0]} #{j[1]}"),
    )

phase("Assemble & Compile VTT")
for vk, en_data, num_chunks in pending_videos:
    merged_cues = []
    for c_idx in range(num_chunks):
        dst_c = TMP_CHUNKS / f"{vk}__c{c_idx:03d}.zh-CN.json"
        merged_cues.extend(json.loads(dst_c.read_text("utf-8"))["cues"])
    out_obj = dict(en_data)
    out_obj["language"] = "zh-CN"
    out_obj["cues"] = merged_cues
    atomic_write_json(SUBS_ZH / f"{vk}.json", out_obj)

if TMP_CHUNKS.exists():
    shutil.rmtree(TMP_CHUNKS)

subprocess.run(["python3", str(VALIDATOR), "--build-vtt"], cwd=str(ROOT), check=True)
final = subprocess.run(["python3", str(VALIDATOR)], cwd=str(ROOT), capture_output=True, text=True)
log(final.stdout.strip())
print(final.stdout)
if final.returncode != 0:
    raise RuntimeError("Subtitle/media validation failed")
