import asyncio
import json
import unicodedata
from collections import Counter
from pathlib import Path

import edge_tts
import fitz  # PyMuPDF
import whisperx

# ================= CONFIGURATION =================
# All paths are relative to the project root.
PDF_PATH = "viewer/assets/books/Gr5-Hindi-Ch10-ThreeFish.pdf"
OUTPUT_AUDIO = "viewer/assets/audio/Gr5-Hindi-Ch10-ThreeFish.mp3"
OUTPUT_JSON = "viewer/assets/sync/Gr5-Hindi-Ch10-ThreeFish.json"

# Pages to narrate: a list of 1-based page numbers, NOT a count.
#   None or "all" -> every page of the PDF
#   [12]          -> only page 12
#   [1, 2, 3]     -> pages 1, 2 and 3
PAGES_TO_PROCESS = None

# Voice & Speed Settings
VOICE = "hi-IN-SwaraNeural"  # Options: "hi-IN-SwaraNeural" (Female), "hi-IN-MadhurNeural" (Male)
SPEED_RATE = "-10%"          # e.g., "-15%" (slower), "+0%" (normal), "+10%" (faster)
DEVICE = "cpu"              # Change to "cuda" if your PyTorch has CUDA support
LANGUAGE_CODE = "hi"        # language for WhisperX forced alignment
# =================================================

# MPEG Layer III tables for walking frames (edge-tts writes MPEG2 Layer III).
_BR_MPEG1_L3 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
_BR_MPEG2_L3 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]
_SR_BY_VERSION = {
    3: [44100, 48000, 32000],  # MPEG1
    2: [22050, 24000, 16000],  # MPEG2
    0: [11025, 12000, 8000],   # MPEG2.5
}


def resolve_pages(pdf_path, pages):
    """Returns 1-based page numbers to process (all pages when pages is None/'all')."""
    doc = fitz.open(pdf_path)
    try:
        page_count = doc.page_count
    finally:
        doc.close()

    if pages is None or (isinstance(pages, str) and pages.strip().lower() == "all"):
        return list(range(1, page_count + 1))

    resolved = []
    for page_num in pages:
        if isinstance(page_num, bool) or not isinstance(page_num, int):
            raise ValueError(f"Page numbers must be integers, got {page_num!r}")
        if page_num < 1 or page_num > page_count:
            raise ValueError(f"Page {page_num} is outside 1..{page_count}")
        if page_num not in resolved:
            resolved.append(page_num)
    if not resolved:
        raise ValueError("PAGES_TO_PROCESS is empty; use None for all pages or a list of page numbers")
    return resolved


def extract_pdf_words(pdf_path, page_numbers):
    """Extracts words/[x0, y0, x1, y1] boxes and per-page narration text."""
    doc = fitz.open(pdf_path)
    pdf_words = []
    page_texts = {}

    try:
        for page_num in page_numbers:
            page = doc[page_num - 1]  # 0-based index
            # Returns tuples: (x0, y0, x1, y1, "word", block_no, line_no, word_no)
            words = page.get_text("words")
            page_texts[page_num] = " ".join(w[4] for w in words)
            for w in words:
                pdf_words.append({
                    "page": page_num,
                    "word": w[4],
                    "bbox": [round(w[0], 2), round(w[1], 2), round(w[2], 2), round(w[3], 2)]
                })
    finally:
        doc.close()

    return pdf_words, page_texts


def strip_mp3_tags(data):
    """Removes leading ID3v2 tags and a trailing ID3v1 tag from raw MP3 bytes."""
    while len(data) >= 10 and data[:3] == b"ID3":
        size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | \
               ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        total = 10 + size
        if data[5] & 0x10:  # footer present
            total += 10
        if total > len(data):
            break
        data = data[total:]
    if len(data) >= 128 and data[-128:-125] == b"TAG":
        data = data[:-128]
    return data


def mp3_frame_duration(data):
    """Exact playback duration (seconds) of an MP3 Layer III byte stream."""
    data = strip_mp3_tags(data)
    total = 0.0
    frames = 0
    i = 0
    n = len(data)

    while i + 4 <= n:
        if data[i] == 0xFF and (data[i + 1] & 0xE0) == 0xE0:
            ver = (data[i + 1] >> 3) & 3
            layer = (data[i + 1] >> 1) & 3
            br_i = (data[i + 2] >> 4) & 15
            sr_i = (data[i + 2] >> 2) & 3
            pad = (data[i + 2] >> 1) & 1
            if ver in _SR_BY_VERSION and layer == 1 and 0 < br_i < 15 and sr_i < 3:
                sr = _SR_BY_VERSION[ver][sr_i]
                if ver == 3:
                    br = _BR_MPEG1_L3[br_i]
                    samples = 1152
                    frame_len = (144 * br * 1000 // sr) + pad
                else:
                    br = _BR_MPEG2_L3[br_i]
                    samples = 576
                    frame_len = (72 * br * 1000 // sr) + pad
                if frame_len > 4 and i + frame_len <= n:
                    total += samples / sr
                    frames += 1
                    i += frame_len
                    continue
        i += 1

    return total if frames else None


async def synthesize_page(text, voice, rate):
    """Generates MP3 bytes and SentenceBoundary segments for one page."""
    communicate = edge_tts.Communicate(
        text=text,
        voice=voice,
        rate=rate,
        boundary="SentenceBoundary"
    )

    audio = bytearray()
    segments = []
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            audio.extend(chunk["data"])
        elif chunk["type"] == "SentenceBoundary":
            segments.append({
                "text": chunk["text"],
                "start": chunk["offset"] / 1e7,
                "end": (chunk["offset"] + chunk["duration"]) / 1e7
            })
    return bytes(audio), segments


async def synthesize_book(page_order, page_texts, voice, rate):
    """Synthesizes each page separately and joins them into one MP3.

    Returns (mp3_bytes, global_segments, total_duration_seconds).
    """
    combined = bytearray()
    all_segments = []
    offset = 0.0

    for page_num in page_order:
        text = page_texts.get(page_num, "").strip()
        if not text:
            print(f"   page {page_num}: no text, skipped")
            continue

        raw, page_segments = await synthesize_page(text, voice, rate)
        frames = strip_mp3_tags(raw)
        if not frames:
            raise RuntimeError(f"edge-tts returned no audio for page {page_num}")

        duration = mp3_frame_duration(frames)
        if duration is None:
            raise RuntimeError(f"Could not parse MP3 frames for page {page_num}")

        combined.extend(frames)
        for seg in page_segments:
            all_segments.append({
                "text": seg["text"],
                "start": offset + seg["start"],
                "end": offset + seg["end"]
            })

        print(f"   page {page_num}: {len(text)} chars, {duration:.2f}s audio, "
              f"{len(page_segments)} sentence(s)")
        offset += duration

    return bytes(combined), all_segments, offset


def clean_word(word):
    """Keeps only Unicode letters and combining marks (drops digits/punctuation)."""
    normalized = unicodedata.normalize("NFC", word)
    return "".join(
        ch for ch in normalized
        if unicodedata.category(ch)[0] in ("L", "M")
    )


def words_match(pdf_word, timed_word):
    if pdf_word == timed_word:
        return True
    if len(pdf_word) >= 2 and len(timed_word) >= 2:
        return pdf_word in timed_word or timed_word in pdf_word
    return False


def map_timestamps_to_pdf(pdf_words, aligned_segments, max_lookahead=25):
    """Matches WhisperX word timestamps back to PDF bounding boxes sequentially."""
    timed_words = []
    for seg in aligned_segments:
        for w in seg.get("words", []):
            if w.get("start") is not None and w.get("end") is not None:
                cleaned = clean_word(w.get("word", ""))
                if cleaned:
                    timed_words.append({
                        "word": cleaned,
                        "start": w["start"],
                        "end": w["end"]
                    })

    sync_data = []
    t_idx = 0
    total_timed = len(timed_words)

    for pdf_w in pdf_words:
        clean_pdf_word = clean_word(pdf_w["word"])
        if not clean_pdf_word:
            continue

        for lookahead in range(max_lookahead + 1):
            if t_idx + lookahead >= total_timed:
                break
            candidate = timed_words[t_idx + lookahead]
            if words_match(clean_pdf_word, candidate["word"]):
                sync_data.append({
                    "page": pdf_w["page"],
                    "word": pdf_w["word"],
                    "start": round(candidate["start"], 3),
                    "end": round(candidate["end"], 3),
                    "bbox": pdf_w["bbox"]
                })
                t_idx += lookahead + 1
                break

    return sync_data, len(timed_words)


def main():
    pages = resolve_pages(PDF_PATH, PAGES_TO_PROCESS)
    print(f"1. Extracting words and coordinates from PDF ({len(pages)} page(s): "
          f"{pages[0]}..{pages[-1]})...")
    pdf_words, page_texts = extract_pdf_words(PDF_PATH, pages)
    if not pdf_words:
        raise ValueError("No selectable text found! If this is a scanned PDF, run OCR first.")
    print(f"   {len(pdf_words)} PDF words extracted")

    print(f"2. Generating audio ({VOICE} at {SPEED_RATE})...")
    mp3_bytes, segments, total_duration = asyncio.run(
        synthesize_book(pages, page_texts, VOICE, SPEED_RATE)
    )
    Path(OUTPUT_AUDIO).parent.mkdir(parents=True, exist_ok=True)
    Path(OUTPUT_AUDIO).write_bytes(mp3_bytes)
    print(f"   wrote {OUTPUT_AUDIO} ({len(mp3_bytes) / 1024:.1f} KB, {total_duration:.2f}s)")

    print("3. Running WhisperX forced alignment for word-level timestamps...")
    audio = whisperx.load_audio(OUTPUT_AUDIO)
    align_model, metadata = whisperx.load_align_model(language_code=LANGUAGE_CODE, device=DEVICE)
    aligned_result = whisperx.align(segments, align_model, metadata, audio, DEVICE)

    print("4. Mapping timestamps to PDF bounding boxes...")
    sync_data, total_timed = map_timestamps_to_pdf(pdf_words, aligned_result["segments"])
    counts = Counter(item["page"] for item in sync_data)
    print(f"   {len(sync_data)} synced PDF words from {total_timed} aligned audio words")
    print("   per page: " + ", ".join(f"{p}:{counts.get(p, 0)}" for p in pages))

    Path(OUTPUT_JSON).parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(sync_data, f, ensure_ascii=False, indent=2)

    print(f"Done! Saved {OUTPUT_AUDIO} and {OUTPUT_JSON} ({len(sync_data)} synced words, "
          f"{total_duration:.2f}s audio).")


if __name__ == "__main__":
    main()
