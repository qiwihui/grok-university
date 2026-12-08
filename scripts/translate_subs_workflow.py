"""Parallel workflow to translate all 25 video English subtitle JSONs into target languages and compile WebVTT."""

import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(WORKSPACES[0]) if WORKSPACES else Path.cwd()
SUBS_DIR = ROOT / "data" / "subtitles"
SUBS_EN = SUBS_DIR / "en"
TMP_CHUNKS = SUBS_DIR / "tmp_chunks"
VALIDATOR = ROOT / "scripts" / "validate_media.py"
CHUNK_SIZE = 120
WAVE = 16

LANG_STYLE = {
    "zh-CN": "natural, concise Simplified Chinese (简体中文) subtitles. Keep proper Chinese punctuation.",
    "zh-TW": "natural, concise Traditional Chinese (繁體中文) subtitles using Taiwan tech phrasing (e.g., 程式碼, 提示詞, 代理, 工作流程, 模型). Keep proper Traditional Chinese punctuation.",
    "ja": "natural, concise spoken Japanese (自然な日本語、です・ます調) subtitles.",
    "ko": "natural, concise spoken Korean (자연스러운 한국어 구어체, 해요체) subtitles.",
}


def atomic_write_json(path: Path, obj: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def check_sub(lang: str, vid_key: str) -> bool:
    p = subprocess.run(["python3", str(VALIDATOR), "--check-sub", lang, vid_key], cwd=str(ROOT), capture_output=True)
    return p.returncode == 0


def check_chunk(lang: str, src_p: Path, dst_p: Path) -> tuple[bool, str]:
    p = subprocess.run(["python3", str(VALIDATOR), "--check-chunk", lang, str(src_p), str(dst_p)], cwd=str(ROOT), capture_output=True, text=True)
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def build_chunk_prompt(lang: str, vid_key: str, src_p: Path, dst_p: Path, extra_err: str = "") -> str:
    err_note = f"\nPrevious validation error(s) to fix:\n{extra_err}\n" if extra_err else ""
    style = LANG_STYLE[lang]
    return f"""Translate the video subtitle cues in `{src_p}` from English into {style}
Write the result directly to `{dst_p}`.
{err_note}
Strict rules:
1. Read `{src_p}` before writing.
2. Output valid JSON with exact structure:
   {{
     "cues": [
       {{"start": <same number>, "end": <same number>, "text": "<translated subtitle>"}},
       ...
     ]
   }}
3. Preserve the EXACT count of cues and the EXACT `start` and `end` numbers for every single cue.
4. Translate naturally for video viewers (spoken tone, crisp phrasing). Keep technical product/tool names intact (`Grok`, `Grok Bot`, `Grok Build`, `SpaceXSI`, `Cursor`, `MCP`, `API`, `CLI`, `PR`, `GitHub`, `Stripe`, `Slack`).
5. NEVER skip cues or wrap JSON in markdown code fences. Write directly with `write_file` (Overwrite: true).
6. Run `python3 {VALIDATOR} --check-chunk {lang} {src_p} {dst_p}` via `run_command` and confirm exit code 0 before calling `finish` with `{{"ok": true}}`."""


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


langs = list(args.get("langs", ["zh-TW", "ja", "ko"]))

phase("Prepare Subtitle Chunks")
en_files = sorted(SUBS_EN.glob("*.json"))
pending_videos = []  # (lang, vk, en_data, num_chunks)
chunk_jobs = []      # (lang, vk, c_idx, src_p, dst_p)

for lang in langs:
    for ef in en_files:
        vk = ef.stem
        if check_sub(lang, vk):
            continue
        data = json.loads(ef.read_text("utf-8"))
        cues = data.get("cues") or []
        num_chunks = len(range(0, len(cues), CHUNK_SIZE))
        pending_videos.append((lang, vk, data, num_chunks))
        lang_tmp = TMP_CHUNKS / lang
        for c_idx, start_i in enumerate(range(0, len(cues), CHUNK_SIZE)):
            src_c = lang_tmp / f"{vk}__c{c_idx:03d}.en.json"
            dst_c = lang_tmp / f"{vk}__c{c_idx:03d}.{lang}.json"
            if not src_c.is_file():
                atomic_write_json(src_c, {"cues": cues[start_i : start_i + CHUNK_SIZE]})
            if not check_chunk(lang, src_c, dst_c)[0]:
                chunk_jobs.append((lang, vk, c_idx, src_c, dst_c))

log(f"Languages={langs}, pending (lang, video) pairs={len(pending_videos)}, chunk jobs={len(chunk_jobs)}")

for i in range(0, len(chunk_jobs), WAVE):
    wave = chunk_jobs[i : i + WAVE]
    phase(f"Wave {i // WAVE + 1}/{(len(chunk_jobs) + WAVE - 1) // WAVE}")
    await parallel(
        wave,
        lambda j: run_safe(build_chunk_prompt(j[0], j[1], j[3], j[4]), f"Sub {j[0]} {j[1]} #{j[2]}"),
    )

phase("Validate & Retry Failed Chunks")
retries = []
for lang, vk, c_idx, src_c, dst_c in chunk_jobs:
    ok, err = check_chunk(lang, src_c, dst_c)
    if not ok:
        retries.append((lang, vk, c_idx, src_c, dst_c, err))

log(f"Chunk retries needed: {len(retries)}")
for i in range(0, len(retries), WAVE):
    r_wave = retries[i : i + WAVE]
    await parallel(
        r_wave,
        lambda j: run_safe(build_chunk_prompt(j[0], j[1], j[3], j[4], j[5]), f"Retry {j[0]} {j[1]} #{j[2]}"),
    )

phase("Assemble & Compile VTT")
for lang, vk, en_data, num_chunks in pending_videos:
    merged_cues = []
    lang_tmp = TMP_CHUNKS / lang
    for c_idx in range(num_chunks):
        dst_c = lang_tmp / f"{vk}__c{c_idx:03d}.{lang}.json"
        merged_cues.extend(json.loads(dst_c.read_text("utf-8"))["cues"])
    out_obj = dict(en_data)
    out_obj["language"] = lang
    out_obj["cues"] = merged_cues
    atomic_write_json(SUBS_DIR / lang / f"{vk}.json", out_obj)

if TMP_CHUNKS.exists():
    shutil.rmtree(TMP_CHUNKS)

subprocess.run(["python3", str(VALIDATOR), "--build-vtt"], cwd=str(ROOT), check=True)
final = subprocess.run(["python3", str(VALIDATOR), "--subs-only"], cwd=str(ROOT), capture_output=True, text=True)
log(final.stdout.strip())
print(final.stdout)
if final.returncode != 0:
    raise RuntimeError("Subtitle validation failed")
