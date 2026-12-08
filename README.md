# Grok University Multilingual Archive

Multilingual static mirror of [learn.grok.com/catalog](https://learn.grok.com/catalog) deployed at [groku.qiwihui.com](https://groku.qiwihui.com).

## Coverage
- **22 catalog items**: All 22 items (4 standalone articles, 6 eLearning courses, 12 recorded webinars) with full text, images, and video embeds; 5 end-of-course quizzes remain marked as login-gated on `learn.grok.com`.
- **5 languages**: `en` (original), `zh-CN`, `zh-TW`, `ja`, `ko`.
- **Videos & Synced Subtitles**: Direct embeds for all 12 Mux + 13 Wistia videos, plus fine-grained `zh-CN` & `en` WebVTT subtitles and playback-synced interactive transcripts on `zh-CN` pages.
- **Audio Narration (`zh-CN`)**: Chinese voice narration MP3s with speed control (`0.8x`–`2x`) for all 59 lessons/articles with source audio.

## Pipeline Scripts
- `scripts/fetch_content.py`: Idempotent fetcher for catalog metadata, course overviews (`--overviews-only`), lesson HTML, Mux WebVTT subtitles, Wistia metadata, and local images. Supports optional `--cookie` / `GROK_LEARN_COOKIE` to backfill login-gated webinars (`studentsOnly`).
- `scripts/extract_mux_subs.py` & `scripts/transcribe_wistia.py`: Extract cue-level Mux English subtitles and locally transcribe all 13 Wistia videos via `mlx-whisper`.
- `scripts/generate_zh_audio.py`: Synthesize 59 `zh-CN` narration MP3s into `site_assets/audio/zh-CN/`.
- `scripts/validate_translations.py` & `scripts/validate_media.py`: Validate UI strings, catalog metadata, overviews, lessons, `zh-CN` audio MP3s, and 25 subtitle sets; `--build-vtt` compiles WebVTT + sync JSON into `site_assets/subs/`.
- `scripts/translate_workflow.py`, `scripts/translate_overviews_workflow.py`, `scripts/translate_subs_workflow.py`: Antigravity `run_workflow` scripts for parallel resumable translation.
- `scripts/build_site.py`: Builds the static site into `dist/` including `CNAME`, `.nojekyll`, `sitemap.xml`, `robots.txt`, Learner Dashboard, Course Overviews, and playback-synced `zh-CN` media players.
- `scripts/verify_site.py`: Verifies links, local assets, audio/subtitle assets, embeds, and HTTP 200 responses on `dist/`.
