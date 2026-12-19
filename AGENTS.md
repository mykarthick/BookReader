# AGENTS.md — LanguageTrainer (BookReader)

Static iPad read-along site. Everything that ships is in `viewer/`; **there is no build step and no test suite**. Deeper docs: `README.md` (architecture/deploy) and `instruction.txt` (adding a lesson). Python helpers at repo root only prepare lesson assets.

## Run / deploy

- Serve locally (required — `file://` breaks `fetch` for PDF/sync/manifest):
  `python -m http.server 8000 --directory viewer` → http://localhost:8000/
  Note: Python's server has no HTTP Range support, so local PDF download/seek is coarser than production.
- Deploy is automatic: `.github/workflows/static.yml` uploads `./viewer` to GitHub Pages on every push to `main`. Local edits are **not live until pushed**. Site: https://mykarthick.github.io/BookReader/
- Shell here is PowerShell (`pwsh`); there is no `head`. Paths/casing matter: GitHub Pages is case-sensitive.

## Layout (all in `viewer/`)

- `index.html` (Home, students from manifest) · `lessons.html` (tiles) · `player.html` (one shared player for all lessons) · `lessons.json` (**the** manifest: `students` + `lessons`)
- Assets under `viewer/assets/`: `books/` PDFs · `audio/` MP3s · `sync/` timing JSON · `thumbs/` tile JPEGs.
- Lesson identity convention: **one base name = manifest `id` = all four asset filenames** (e.g. `Gr5-Hindi-Ch10-ThreeFish`). Manifest paths are relative to `viewer/` and must match disk casing exactly.
- PDF.js 3.11.174 (cdnjs) runs **only** in `player.html`. Keep `lessons.html` PDF-free: it must rely on the manifest `thumbnail` + `duration` fields, falling back to a numeral tile and an MP3 metadata probe only when they're missing. Do not add `duration`/`thumbnail` removals casually — they exist to keep Lessons from loading PDFs/audio.
- New student ids need a `body.theme-<id>` CSS accent rule (only `raksha`/`harish` are themed; unknown ids fall back to reed).

## Player audio — do not "simplify" this

`viewer/player.html` uses a hybrid design that was reached by on-device testing; reverting any piece reintroduces a fixed bug:

- Playback is the streaming `<audio>` element with `preservesPitch = true` set in `applyRate`. **Do not move rate control to `AudioBufferSourceNode.playbackRate`** — that resamples and pitch-shifts badly at 0.5x/0.75x on mobile (tested). The element's own time-stretch keeps pitch natural.
- The element is routed `MediaElementAudioSourceNode → GainNode → destination`. One-shot word stops are scheduled as gain silence on the audio clock: `stopCtx = anchor + (wordEnd − currentTime)/rate + WORD_STOP_LATENCY`, anchored on the **`playing` event**, not on `play()` — mobile seek latency otherwise skews the stop into the next word. `WORD_STOP_LATENCY` (currently 0) is the single tune point if stops land early/late on a device.
- Every pause/seek/`pagehide` must go through `invalidateWordSchedule()` + gain reset, or audio gets stuck silent. The `AudioContext` is created/resumed only inside gesture handlers (iOS requirement). The rAF `maybeStopWordOnce()` check is only a backup; the scheduled gain is what guarantees no bleed.
- One-shot semantics: tap / Prev word / Next word / Play current word play only that word, then pause **back at its start (+0.01s)** so Play replays it. Prev restarts the current word if >0.25s in. Play current word forces 0.50x and restores the prior rate after the word. Default rate is 0.50x.
- Responsive breakpoint is `max-width: 767px` across index/lessons/player; PDF is fit-to-width and re-rendered on resize/orientation.

## Sync JSON contract

Array sorted by `start`; entries `{page, word, start, end, bbox}` with 1-based `page`, seconds into the single lesson MP3, and `bbox` in PDF points (PyMuPDF `get_text("words")`). The current lesson narrates **all 12 pages as-is, including headers/page numbers/exercises** — don't "clean" those tokens out of new sync files without checking `build_sync.py`'s mapping filters, which were hardened for exactly this.

## Lesson tooling (root Python scripts)

- Install: `python -m pip install -r requirements.txt` (PyMuPDF, edge-tts, WhisperX). **ffmpeg must be on PATH separately** (WhisperX needs it); GPU is optional (`DEVICE = "cuda"` + CUDA torch wheels first).
- `build_sync.py`: edit only the CONFIG constants at the top (`PDF_PATH`, `OUTPUT_AUDIO`, `OUTPUT_JSON`, `VOICE`, `SPEED_RATE`, `LANGUAGE_CODE`, `DEVICE`). `PAGES_TO_PROCESS` is a list of **1-based page numbers** — `None`/`"all"` = whole PDF, `[12]` = page 12 only. It synthesizes per page and joins MP3 **frames** with exact walked durations to offset timestamps — don't replace that with naive byte concatenation or estimated durations, offsets will drift. There is a `.venv/` in the repo root; `.gitignore` covers it and `__pycache__/`.
- Thumbnail/duration: `python make_thumb.py viewer/assets/books/<id>.pdf viewer/assets/thumbs/<id>.jpg --audio viewer/assets/audio/<id>.mp3` (needs only PyMuPDF; prints manifest fields).
- Quick verification (no test suite exists): `python -m py_compile build_sync.py make_thumb.py`; for `player.html` JS changes, extract the inline `<script>` and run `node --check` on it, then test on a real mobile browser over the deployed site — desktop-only timing checks have repeatedly passed while mobile failed.

## Git conventions (standing user instruction)

- **Commit/push only when the user explicitly says so** ("commit and push"/"push"). Never commit experimental/test copies preemptively; experiments go in a scratch copy and are promoted by replacing the real file only after on-device validation.
- Default branch is `main`; pushing deploys production immediately via the Pages workflow.
