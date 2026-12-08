"""Parallel translation workflow using Antigravity run_workflow primitives."""

import json
import subprocess
from pathlib import Path

ROOT = Path(WORKSPACES[0]) if WORKSPACES else Path.cwd()
NORM_DIR = ROOT / "data" / "normalized"
TRANS_DIR = ROOT / "data" / "translations"
VALIDATOR = ROOT / "scripts" / "validate_translations.py"

LANG_SPECS = {
    "zh-CN": "Simplified Chinese (简体中文): idiomatic, crisp Chinese technical prose using standard Mainland terminology.",
    "zh-TW": "Traditional Chinese (繁體中文 / 台灣用語): idiomatic Traditional Chinese using natural Taiwanese terminology (e.g. 影片, 檔案, 程式設計, 模型, 伺服器).",
    "ja": "Japanese (日本語): natural, clear technical Japanese in polite desu/masu (です・ます) form.",
    "ko": "Korean (한국어): natural, clear technical Korean in polite 합니다/해요 form.",
}


def run_validator_catalog(lang: str) -> tuple[bool, str]:
    p = subprocess.run(
        ["python3", str(VALIDATOR), "--check-catalog", lang],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def run_validator_single(lang: str, slug: str, lesson_slug: str) -> tuple[bool, str]:
    p = subprocess.run(
        ["python3", str(VALIDATOR), "--check-single", lang, slug, lesson_slug],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def build_catalog_job(lang: str) -> str:
    src = str(NORM_DIR / "catalog.json")
    dst = str(TRANS_DIR / lang / "catalog.json")
    return f"""Translate or update the catalog metadata into {LANG_SPECS[lang]}.

Read: {src}
If {dst} already exists, read it first and preserve its existing translated entries, adding/updating any missing slugs from {src}.
Write valid JSON to: {dst}

Required output JSON schema:
{{
  "items": {{
    "<slug>": {{
      "title": "<translated title>",
      "description": "<translated description>",
      "lessonTitles": {{
        "<lesson_slug>": "<translated lesson title>"
      }}
    }}
  }}
}}

Rules:
- Include ALL slugs from source `items`, and ALL `lessonTitles` slugs for each item.
- Keep brand names (`Grok`, `Grok Bot`, `Grok Build`, `SpaceXSI`, `Cursor`, `MCP`, `GitHub`) natural and recognizable.
- Write ONLY valid JSON using write_file (Overwrite: true). Do not wrap in markdown fences.
- After writing, run `python3 {VALIDATOR} --check-catalog {lang}` via run_command to verify it exits 0.
- Then call `finish` with `{{"ok": true}}`."""


def build_lesson_job(lang: str, items: list[dict], extra_err: str = "") -> str:
    file_blocks = []
    checks = []
    for it in items:
        slug = it["slug"]
        lslug = it["lessonSlug"]
        src_meta = str(NORM_DIR / "lessons" / slug / f"{lslug}.meta.json")
        src_html = str(NORM_DIR / "lessons" / slug / f"{lslug}.html")
        dst_meta = str(TRANS_DIR / lang / "lessons" / slug / f"{lslug}.meta.json")
        dst_html = str(TRANS_DIR / lang / "lessons" / slug / f"{lslug}.html")
        file_blocks.append(
            f"- Unit `{slug}/{lslug}` (hasHtml={it['hasHtml']}, transcriptEntries={it['transcriptCount']}):\n"
            f"  - Source meta: `{src_meta}` -> Target meta: `{dst_meta}`\n"
            + (f"  - Source html: `{src_html}` -> Target html: `{dst_html}`\n" if it["hasHtml"] else "  - (No HTML file for this unit; meta only)\n")
        )
        checks.append(f"python3 {VALIDATOR} --check-single {lang} {slug} {lslug}")

    err_note = f"\nPrevious validation errors to fix:\n{extra_err}\n" if extra_err else ""
    units_text = "\n".join(file_blocks)
    check_cmd = " && ".join(checks)
    return f"""Translate the Grok University lesson unit(s) below into {LANG_SPECS[lang]}.
{err_note}
Units:
{units_text}

Strict rules:
1. Read every source file listed above before writing.
2. For `.meta.json`: keep the exact JSON structure (`courseSlug`, `lessonSlug`, `type`, `videos`), translate `title` and EVERY `videos[i].transcript[j].text` entry (keep `start`, `id`, `provider`, `embedUrl`, `durationSeconds`, `thumbnailUrl` untouched).
3. For `.html`: translate all human-readable prose faithfully and naturally:
   - Translate headings, paragraphs, list items, table headers/cells, tab labels (`Watch it!`, `Read it!`), `<gb-prompt-demo title="...">`, `<gb-user>`, `<gb-agent>`, `alt`/`title` attributes.
   - NEVER translate code inside `<pre><code>`, shell commands, CLI flags, API identifiers, HTML tag names, attributes (`class`, `id`, `role`, `aria-controls`, `src`, `href`), or ANY `src`/`href` URLs.
   - Keep `<iframe ...>`, `<img ...>`, `<video ...>`, `<source ...>`, and `<pre>` blocks intact with the exact same URLs and counts.
   - Write raw HTML directly with `write_file` (Overwrite: true). NEVER wrap output in ```html fences.
4. Brand terms (`Grok`, `Grok Bot`, `Grok Build`, `SpaceXSI`, `Cursor`, `MCP`, `GitHub`, `API`, `CLI`, `JSON`) remain in English/standard form.
5. Verify your outputs by running: `{check_cmd}`
6. Only after the check exits 0, call `finish` with `{{"ok": true}}`."""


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
            return {"ok": bool(res and res.get("ok")), "err": ""}
        except Exception as exc:
            if attempt == 1:
                return {"ok": False, "err": str(exc)}
    return {"ok": False, "err": "unknown"}


phase("Phase 1: Translate Catalog Metadata")
cat_langs = [lang for lang in LANG_SPECS if not run_validator_catalog(lang)[0]]
log(f"Catalog languages needing translation: {cat_langs}")
if cat_langs:
    await parallel(cat_langs, lambda l: run_safe(build_catalog_job(l), f"Catalog {l}"))

phase("Phase 2: Plan Lesson Translation Chunks")
norm_cat = json.loads((NORM_DIR / "catalog.json").read_text("utf-8"))
all_units = []
for it in norm_cat["items"]:
    slug = it["slug"]
    for lt in it["lessonTitles"]:
        if lt["access"] != "open":
            continue
        lslug = lt["slug"]
        meta_p = NORM_DIR / "lessons" / slug / f"{lslug}.meta.json"
        html_p = NORM_DIR / "lessons" / slug / f"{lslug}.html"
        meta = json.loads(meta_p.read_text("utf-8"))
        html_len = len(html_p.read_text("utf-8")) if html_p.is_file() else 0
        t_list = []
        for v in meta.get("videos") or []:
            t_list.extend(v.get("transcript") or [])
        t_len = sum(len(x.get("text", "")) for x in t_list)
        all_units.append({
            "slug": slug,
            "lessonSlug": lslug,
            "hasHtml": html_p.is_file() and html_len > 0,
            "transcriptCount": len(t_list),
            "weight": html_len + t_len * 2,
        })

# Build size-capped chunks per (lang, courseSlug) skipping already-valid units
jobs = []
for lang in LANG_SPECS:
    pending_by_course = {}
    for u in all_units:
        ok, _ = run_validator_single(lang, u["slug"], u["lessonSlug"])
        if not ok:
            pending_by_course.setdefault(u["slug"], []).append(u)
    for slug, units in pending_by_course.items():
        cur_batch = []
        cur_weight = 0
        for u in units:
            # Cap batch at ~14k weighted chars and max 3 units so flash agents stay fast & accurate
            if cur_batch and (cur_weight + u["weight"] > 14000 or len(cur_batch) >= 3):
                jobs.append((lang, slug, cur_batch))
                cur_batch = [u]
                cur_weight = u["weight"]
            else:
                cur_batch.append(u)
                cur_weight += u["weight"]
        if cur_batch:
            jobs.append((lang, slug, cur_batch))

log(f"Total pending lesson batches: {len(jobs)}")

WAVE_SIZE = 10
for w_idx in range(0, len(jobs), WAVE_SIZE):
    wave = jobs[w_idx : w_idx + WAVE_SIZE]
    phase(f"Wave {w_idx // WAVE_SIZE + 1}/{(len(jobs) + WAVE_SIZE - 1) // WAVE_SIZE}")
    await parallel(
        wave,
        lambda job: run_safe(
            build_lesson_job(job[0], job[2]),
            f"{job[0]} {job[1]} ({len(job[2])})",
        ),
    )

phase("Phase 3: Validate & Retry Failed Units")
retry_units = []
for lang in LANG_SPECS:
    for u in all_units:
        ok, err = run_validator_single(lang, u["slug"], u["lessonSlug"])
        if not ok:
            retry_units.append((lang, u, err))

log(f"Units needing retry after wave pass: {len(retry_units)}")
if retry_units:
    for r_idx in range(0, len(retry_units), WAVE_SIZE):
        r_wave = retry_units[r_idx : r_idx + WAVE_SIZE]
        await parallel(
            r_wave,
            lambda item: run_safe(
                build_lesson_job(item[0], [item[1]], extra_err=item[2]),
                f"Retry {item[0]} {item[1]['slug']}/{item[1]['lessonSlug']}",
            ),
        )

# Final check
final_p = subprocess.run(["python3", str(VALIDATOR)], cwd=str(ROOT), capture_output=True, text=True)
log(final_p.stdout.strip())
print(final_p.stdout)
if final_p.returncode != 0:
    print(final_p.stderr)
    raise RuntimeError("Translation validation failed after retries")
