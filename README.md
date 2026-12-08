# Grok University Multilingual Archive

Multilingual static mirror of [learn.grok.com/catalog](https://learn.grok.com/catalog) deployed at [groku.qiwihui.com](https://groku.qiwihui.com).

## Coverage
- **22 catalog items**: All 22 items (4 standalone articles, 6 eLearning courses, 12 recorded webinars) with full text, images, and video embeds; 5 end-of-course quizzes remain marked as login-gated on `learn.grok.com`.
- **5 languages**: `en` (original), `zh-CN`, `zh-TW`, `ja`, `ko`.
- **Videos & Subtitles**: Unified HLS video player for all 12 Mux + 13 Wistia videos, with in-video WebVTT `<track>` captions across all 5 languages (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`).
- **Multilingual Audio Narration**: Voice narration MP3s with speed control (`0.8x`–`2x`) for all 59 lessons/articles with source audio across all 5 languages (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`).

## Pipeline Scripts
- `scripts/fetch_content.py`: Idempotent fetcher for catalog metadata, course overviews (`--overviews-only`), lesson HTML, Mux WebVTT subtitles, Wistia metadata, and local images. Supports optional `--cookie` / `GROK_LEARN_COOKIE` to backfill login-gated webinars (`studentsOnly`).
- `scripts/extract_mux_subs.py` & `scripts/transcribe_wistia.py`: Extract cue-level Mux English subtitles and locally transcribe all 13 Wistia videos via `mlx-whisper`.
- `scripts/generate_audio.py`: Synthesize 59 narration MP3s per language (`en`, `zh-CN`, `zh-TW`, `ja`, `ko`) into `site_assets/audio/<lang>/`.
- `scripts/validate_translations.py` & `scripts/validate_media.py`: Validate UI strings, catalog metadata, overviews, lessons, 5-language audio MP3s, and 25 subtitle sets across 5 languages; `--build-vtt` compiles WebVTT files into `site_assets/subs/`.
- `scripts/translate_workflow.py`, `scripts/translate_overviews_workflow.py`, `scripts/translate_subs_workflow.py`: Antigravity `run_workflow` scripts for parallel resumable translation.
- `scripts/build_site.py`: Builds the static site into `dist/` including `CNAME`, `.nojekyll`, `favicon.svg`, `sitemap.xml` (multilingual `xhtml:link` alternates), `robots.txt` (AI search crawler rules), `llms.txt` / `llms-full.txt` & per-page `index.md` twins, JSON-LD / Open Graph metadata, Learner Dashboard, Course Overviews, multilingual audio cards, and unified HLS video players with in-video subtitles.
- `scripts/verify_site.py`: Verifies links, local assets, multilingual audio/subtitle assets, embeds, SEO metadata/JSON-LD, XML sitemap, `llms.txt`/Markdown twins, and HTTP 200 responses on `dist/`.
