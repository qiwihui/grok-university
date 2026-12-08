# Grok University Multilingual Archive

Multilingual static mirror of [learn.grok.com/catalog](https://learn.grok.com/catalog) deployed at [groku.qiwihui.com](https://groku.qiwihui.com).

## Coverage
- **22 catalog items**: All 22 items (4 standalone articles, 6 eLearning courses, 12 recorded webinars) with full text, images, and video embeds; 5 end-of-course quizzes remain marked as login-gated on `learn.grok.com`.
- **5 languages**: `en` (original), `zh-CN`, `zh-TW`, `ja`, `ko`.
- **Videos & Transcripts**: Direct Mux (`player.mux.com`) and Wistia (`fast.wistia.net`) embeds, plus extracted and translated timestamped transcripts for all 12 Mux video lessons.

## Pipeline Scripts
- `scripts/fetch_content.py`: Idempotent fetcher for catalog metadata, lesson HTML, Mux WebVTT subtitles, Wistia metadata, and local images. Supports optional `--cookie` / `GROK_LEARN_COOKIE` to backfill login-gated webinars (`studentsOnly`).
- `scripts/validate_translations.py`: Validates UI strings, catalog metadata, and all translated lesson HTML/metadata files against source invariants.
- `scripts/translate_workflow.py`: Antigravity `run_workflow` script for parallel resumable translation.
- `scripts/build_site.py`: Builds the static site into `dist/` including `CNAME`, `.nojekyll`, `sitemap.xml`, and `robots.txt`.
- `scripts/verify_site.py`: Verifies links, local assets, embeds, and HTTP 200 responses on `dist/`.
