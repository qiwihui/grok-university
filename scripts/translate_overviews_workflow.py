"""Parallel workflow to translate all course overviews into zh-CN, zh-TW, ja, and ko."""

import subprocess
from pathlib import Path

ROOT = Path(WORKSPACES[0]) if WORKSPACES else Path.cwd()
NORM_DIR = ROOT / "data" / "normalized" / "overviews"
TRANS_DIR = ROOT / "data" / "translations"
VALIDATOR = ROOT / "scripts" / "validate_translations.py"

LANG_SPECS = {
    "zh-CN": "Simplified Chinese (简体中文): natural, crisp Mainland Chinese technical prose.",
    "zh-TW": "Traditional Chinese (繁體中文 / 台灣用語): natural Taiwanese terminology (e.g. 影片, 檔案, 程式設計, 模型).",
    "ja": "Japanese (日本語): polite, natural technical Japanese in desu/masu (です・ます) style.",
    "ko": "Korean (한국어): polite, natural technical Korean in 합니다/해요 style.",
}


def check_overview(lang: str, slug: str) -> tuple[bool, str]:
    p = subprocess.run(
        ["python3", str(VALIDATOR), "--check-overview", lang, slug],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    return p.returncode == 0, (p.stdout + p.stderr).strip()


def build_job(lang: str, slugs: list[str], extra_err: str = "") -> str:
    pairs = []
    checks = []
    for slug in slugs:
        src = str(NORM_DIR / f"{slug}.json")
        dst = str(TRANS_DIR / lang / "overviews" / f"{slug}.json")
        pairs.append(f"- `{slug}`: read `{src}` -> write `{dst}`")
        checks.append(f"python3 {VALIDATOR} --check-overview {lang} {slug}")

    err_note = f"\nPrevious validation error(s) to fix:\n{extra_err}\n" if extra_err else ""
    return f"""Translate the course overview JSON file(s) below into {LANG_SPECS[lang]}.
{err_note}
Files:
{chr(10).join(pairs)}

Strict rules:
1. Read each source JSON file before writing its target file.
2. Output JSON schema (exact keys):
   {{
     "slug": "<same slug>",
     "tags": ["<translated tag>", ...],
     "tabs": [
       {{"id": "<same id>", "label": "<translated label>", "html": "<translated HTML>"}},
       ...
     ]
   }}
3. Preserve `slug`, `tags` array length, `tabs` array length and exact `id` values (`spxdesc`, `spxwhof`, `spxbadg`).
4. Translate `tags` naturally (e.g. `Product: Grok Bot` -> keep `Grok Bot`, translate prefix; `Function: All functions` -> localized equivalent; `Level: Directing` -> localized equivalent).
5. Translate each tab's `label` (e.g. `Description`, `Who It's For`, `Earn Your Badge`) and `html` prose faithfully while keeping all HTML tags, attributes, links (`href`), and brand names (`Grok`, `Grok Bot`, `Grok Build`, `SpaceXSI`, `Cursor`, `MCP`) intact.
6. Write ONLY valid JSON via `write_file` (Overwrite: true), with no markdown code fences.
7. Verify by running: `{" && ".join(checks)}`
8. Only after the check exits 0, call `finish` with `{{"ok": true}}`."""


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


all_slugs = sorted(p.stem for p in NORM_DIR.glob("*.json"))
jobs = []
for lang in LANG_SPECS:
    pending = [s for s in all_slugs if not check_overview(lang, s)[0]]
    for i in range(0, len(pending), 3):
        jobs.append((lang, pending[i : i + 3]))

phase("Translate Course Overviews")
log(f"Pending overview batches: {len(jobs)}")
WAVE = 8
for i in range(0, len(jobs), WAVE):
    wave = jobs[i : i + WAVE]
    phase(f"Wave {i // WAVE + 1}/{(len(jobs) + WAVE - 1) // WAVE}")
    await parallel(wave, lambda j: run_safe(build_job(j[0], j[1]), f"Overview {j[0]} ({len(j[1])})"))

phase("Validate & Retry")
retries = []
for lang in LANG_SPECS:
    for s in all_slugs:
        ok, err = check_overview(lang, s)
        if not ok:
            retries.append((lang, s, err))

log(f"Retries needed: {len(retries)}")
if retries:
    await parallel(retries, lambda r: run_safe(build_job(r[0], [r[1]], r[2]), f"Retry {r[0]} {r[1]}"))

final = subprocess.run(["python3", str(VALIDATOR)], cwd=str(ROOT), capture_output=True, text=True)
log(final.stdout.strip())
print(final.stdout)
if final.returncode != 0:
    raise RuntimeError("Overview translation validation failed")
