# Reading Practice — iPad Read-Along App

A static, iPad-first read-along site. The app chrome (Home and Lessons) is plain English and
language-neutral, so the same app can host lessons in any language; only lesson content comes
from `viewer/lessons.json`. The current lesson is **तीन मछलियाँ** (*Three Fish*), lesson id
`Gr5-Hindi-Ch10-ThreeFish` — a full 12-page chapter with 16:05 of narration.

Everything that ships lives in `viewer/`. There is **no build step**: add a lesson by dropping its
files into the right `viewer/assets/` subfolder and adding an entry to `viewer/lessons.json`.

## Flow

1. `viewer/index.html` — **Home**: pick a student (pads come from `lessons.json`).
2. `viewer/lessons.html?student=<id>` — **Lessons**: tiles for that student. Thumbnail images and
   durations come from the manifest, so this page never loads lesson PDFs or PDF.js (it only
   probes audio metadata for a lesson where `duration` is omitted).
3. `viewer/player.html?lesson=<id>&student=<id>` — **Player**: one shared page that loads the
   lesson's PDF, MP3 and sync JSON from `viewer/assets/`.

Player controls (English captions, touch-sized):

| Control | Behaviour |
| --- | --- |
| **Play / Pause** | Starts/stops audio. Resuming re-arms auto page-follow. Default speed is **0.50x**. |
| **Speed** `0.50x … 1.5x` | Changes playback rate without losing position. |
| **Prev word / Next word** | Plays only the target word, flips to its page and highlights it, then pauses at the start of that word so Play resumes from it. Prev restarts the current word if more than 0.25s in. |
| **Play current word** | Plays only the current word at **0.50x**, then pauses at the start of that word. |
| **Prev page / Next page** | Browses PDF pages independently; audio keeps playing and auto page-flip is suspended until Play, a word jump, or a word tap. |
| **Seek bar** | Drag to seek; shows elapsed / total time. |
| **Tap a word on the page** | Plays only that word, then pauses at the start of that word; pressing Play resumes from the same word. |
| Keyboard | `Space` play/pause · `←`/`→` word · `PageUp`/`PageDown` page |

## Layout

```
LanguageTrainer-V1/
├─ viewer/                    ← GitHub Pages root (static, no build)
│  ├─ index.html            Home (fetches lessons.json)
│  ├─ lessons.html          Lessons (fetches lessons.json; no PDF loading)
│  ├─ player.html           Shared player for every lesson
│  ├─ lessons.json          THE manifest: students + lessons
│  └─ assets/
│     ├─ books/             ← textbook PDFs
│     │  └─ Gr5-Hindi-Ch10-ThreeFish.pdf
│     ├─ audio/             ← narration audio (full chapter, one MP3)
│     │  └─ Gr5-Hindi-Ch10-ThreeFish.mp3
│     ├─ sync/              ← word timing JSON
│     │  └─ Gr5-Hindi-Ch10-ThreeFish.json
│     └─ thumbs/            ← lesson-tile cover images
│        └─ Gr5-Hindi-Ch10-ThreeFish.jpg
├─ make_thumb.py            helper: render a PDF page-1 thumbnail (+ optional MP3 duration)
├─ requirements.txt         Python packages for the lesson-building helpers
├─ build_sync.py            audio + sync builder (edge-tts + WhisperX)
└─ instruction.txt          step-by-step guide for creating a new lesson
```

## Adding a lesson (no build)

Step-by-step instructions are in **`instruction.txt`** (includes sync format, thumbnail/duration
helper and a test checklist). The short version:

1. Put the lesson files in the matching subfolder of `viewer/assets/`, using **one base name for
   all four files and the manifest `id`**. For the current lesson the base name is
   `Gr5-Hindi-Ch10-ThreeFish`:

   ```
   viewer/assets/books/Gr5-Hindi-Ch10-ThreeFish.pdf
   viewer/assets/audio/Gr5-Hindi-Ch10-ThreeFish.mp3
   viewer/assets/sync/Gr5-Hindi-Ch10-ThreeFish.json
   viewer/assets/thumbs/Gr5-Hindi-Ch10-ThreeFish.jpg
   ```

   - `assets/books/` — the textbook **PDF** (needs real selectable text, not scanned images — word
     boxes come from the PDF text layer),
   - `assets/audio/` — the narration **MP3** (one track for the whole narrated range),
   - `assets/sync/` — the **sync JSON**: an array sorted by `start`, each entry
     `{ "page": 1, "word": "…", "start": 0.321, "end": 0.582, "bbox": [x0, y0, x1, y1] }`
     where `page` is the 1-based PDF page, times are seconds in the MP3, and `bbox` is in PDF
     points (what PyMuPDF's `page.get_text("words")` returns). Sync entries only need to cover
     the pages you narrate; other pages still work as browsable pages.
   - `assets/thumbs/` — a **thumbnail JPEG** of page 1 (recommended; keeps Lessons free of PDF
     loads).
2. Make the thumbnail and measure the audio duration (optional but keeps Lessons completely free
   of PDF/audio loads):

   ```powershell
   python make_thumb.py viewer/assets/books/your-lesson.pdf viewer/assets/thumbs/your-lesson.jpg --audio viewer/assets/audio/your-lesson.mp3
   ```

   This writes a 220px-wide JPEG (~20 KB) and prints the `thumbnail` + `duration` fields for the
   manifest. It needs PyMuPDF (`pip install pymupdf`). If you skip this step, the tile simply
   shows the lesson numeral instead of a cover, and duration falls back to an MP3 metadata probe.
3. Add an entry to `viewer/lessons.json`:

```json
{
  "id": "your-lesson",
  "number": 2,
  "title": "Lesson title in the lesson's language",
  "subtitle": "English subtitle",
  "lang": "hi",
  "pdf": "assets/books/your-lesson.pdf",
  "audio": "assets/audio/your-lesson.mp3",
  "sync": "assets/sync/your-lesson.json",
  "duration": "16:05",
  "thumbnail": "assets/thumbs/your-lesson.jpg",
  "students": ["raksha"]
}
```

   - `id` — unique identifier, ideally identical to the asset base name; used in
     `player.html?lesson=<id>`. Paths are case-sensitive on GitHub Pages, so keep the file names
     and manifest paths exactly the same.
   - `number` — shown on the tile; optional (defaults to the lesson's position).
   - `title` / `subtitle` — the only lesson-specific text shown. Hindi title renders with `lang`.
   - `lang` — optional BCP-47 tag (`hi`, `ta`, `fr`…); applied to the title/heading. Omit for
     English.
   - `pdf` / `audio` / `sync` — paths relative to `viewer/`; keep PDFs in `assets/books/`, audio in
     `assets/audio/` and sync JSON in `assets/sync/`.
   - `students` — which student ids see the tile. A student with none gets the English empty state.
   - `duration` — tile duration text (e.g. `"1:40"`). When present, Lessons does not fetch audio
     metadata at all; if omitted, it probes the MP3 metadata as a fallback.
   - `thumbnail` — path to a small page-1 cover image in `assets/thumbs/` (rendered with
     `make_thumb.py`). If omitted or the image fails to load, the tile shows its numeral instead.
4. Commit and push. That's it — no build step, no HTML edits.

### How to produce the audio + sync

`build_sync.py` extracts PDF words with PyMuPDF, generates MP3 narration with `edge-tts`
(page by page, joined into one MP3), aligns word timings with WhisperX, then maps them back to
PDF words and writes the sync JSON. Edit the constants at the top rather than overwriting existing
assets unintentionally; for another language also change `VOICE` and `LANGUAGE_CODE`.

- `PAGES_TO_PROCESS` is a list of 1-based **page numbers**, not a page count: `None` (or
  `"all"`) narrates every page of the PDF; `[12]` narrates only page 12; `[1, 2, 3]` narrates
  those three pages.
- Each selected page is synthesized separately and its MP3 frames are joined into one track,
  so a whole-book narration stays within edge-tts request limits. Sync times are offset to match
  the combined audio.

Any method that produces the same JSON shape works. Install its dependencies with
`pip install -r requirements.txt` (PyMuPDF, edge-tts, WhisperX); WhisperX also needs `ffmpeg` on
PATH and is much faster with an NVIDIA GPU.

## Students

Add or rename students in `viewer/lessons.json`:

```json
"students": [
  { "id": "raksha", "name": "Raksha" },
  { "id": "harish", "name": "Harish" }
]
```

Home and Lessons pick up the list automatically. Raksha (lotus pink) and Harish (marigold) have
fixed accents; any other student id uses the reed accent unless you add a `.theme-<id>` rule (and
`.pad-<id>` on Home) in the CSS.

## Preview locally

`file://` is not supported (PDF.js fetches the PDF and sync JSON with `fetch`, which browsers
block from `file://`). Serve over HTTP instead:

```powershell
python -m http.server 8000 --directory viewer
# then open http://localhost:8000/
```

Note: Python's built-in server does not support HTTP Range requests, so PDF.js downloads the whole
PDF and audio seeking may be coarse locally; GitHub Pages supports Range requests.

## Deploy to GitHub Pages

1. `git init`, commit everything (including `viewer/`), push to a GitHub repository.
2. Repo → **Settings → Pages** → Source: *Deploy from a branch* → branch `main`, folder `/viewer` → Save.
3. Site: `https://<user>.github.io/<repo>/`. All URLs are relative, so sub-path hosting works.
   Assets are served as normal static files, so they're cached independently and the HTML pages
   stay tiny (~5–35 KB).

## Design notes

- Palette: deep pond teal (`#0E3536`), water (`#17564F`), paper (`#F1F5EC`), reed (`#8FD6BF`),
  lotus pink (`#F26D8D`, Raksha) and marigold (`#F5A83B`, Harish). Student accent is `--accent`
  via `body.theme-<studentId>`.
- Type: **Mukta** for all UI and headings (Google Fonts with system fallbacks). No
  script-specific fonts or strings are hard-coded in Home/Lessons.
- **Lessons page loads no PDFs and no PDF.js**: tile covers are small pre-rendered JPEGs
  (`thumbnail`) and durations come from the manifest, so ten lessons cost only a few hundred KB
  on Lessons. The player is the only place PDF.js (3.11.174 from cdnjs) runs; it fetches the
  lesson PDF/MP3/sync from `viewer/assets/` and needs internet access for the worker and Google
  Fonts.
- Tapping a word, pressing Prev word / Next word (or `←`/`→`), or pressing **Play current word**
  plays only that word and pauses back at its start, so pressing Play replays the same word
  before continuing normally. The **Play current word** button forces 0.50x for that one-shot.
