#!/usr/bin/env python3
"""Create a small lesson-tile thumbnail from a PDF's first page.

Usage:
  python make_thumb.py viewer/assets/books/your.pdf viewer/assets/thumbs/thumb_lesson2.jpg
  python make_thumb.py viewer/assets/books/your.pdf viewer/assets/thumbs/thumb_lesson2.jpg --audio viewer/assets/audio/your.mp3

Writes a 220px-wide JPEG of page 1 (quality 72) and prints the fields to paste
into viewer/lessons.json. With --audio it also measures the MP3 duration so the
Lessons page does not need to fetch audio metadata. Requires PyMuPDF.
"""

import argparse
import sys
from pathlib import Path

# MPEG Layer III tables for duration estimation (edge-tts writes MPEG2 Layer III)
_BR_MPEG1_L3 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320]
_BR_MPEG2_L3 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]
_SR = {
    3: [44100, 48000, 32000],  # MPEG1
    2: [22050, 24000, 16000],  # MPEG2
    0: [11025, 12000, 8000],   # MPEG2.5
}


def ensure_ascii_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def fmt_duration(sec):
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def mp3_duration_seconds(data):
    """Estimate the duration of an MP3 by walking its Layer III frame headers."""
    total = 0.0
    frames = 0
    i = 0
    n = len(data)
    # Skip an ID3v2 tag if present
    if n > 10 and data[:3] == b"ID3":
        size = ((data[6] & 0x7F) << 21) | ((data[7] & 0x7F) << 14) | ((data[8] & 0x7F) << 7) | (data[9] & 0x7F)
        i = 10 + size
    while i < n - 4:
        if data[i] == 0xFF and (data[i + 1] & 0xE0) == 0xE0:
            ver = (data[i + 1] >> 3) & 3
            layer = (data[i + 1] >> 1) & 3
            br_i = (data[i + 2] >> 4) & 15
            sr_i = (data[i + 2] >> 2) & 3
            pad = (data[i + 2] >> 1) & 1
            if ver in _SR and layer == 1 and 0 < br_i < 15 and sr_i < 3:
                sr = _SR[ver][sr_i]
                if ver == 3:
                    br = _BR_MPEG1_L3[br_i]
                    samples = 1152
                    frame_len = (144 * br * 1000 // sr) + pad
                else:
                    br = _BR_MPEG2_L3[br_i]
                    samples = 576
                    frame_len = (72 * br * 1000 // sr) + pad
                if frame_len > 4:
                    total += samples / sr
                    frames += 1
                    i += frame_len
                    continue
        i += 1
    return total if frames else None


def render_thumbnail(pdf_path, out_path, width=220, quality=72):
    try:
        import pymupdf as fitz
    except ImportError:
        try:
            import fitz
        except ImportError:
            raise SystemExit("PyMuPDF is required for thumbnails: pip install pymupdf")
    doc = fitz.open(pdf_path)
    try:
        page = doc[0]
        zoom = width / page.rect.width
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
        raw = pix.tobytes("jpeg", jpg_quality=quality)
    finally:
        doc.close()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(raw)
    return len(raw)


def main():
    ensure_ascii_stdout()
    ap = argparse.ArgumentParser(description="Render page 1 of a PDF as a lesson-tile thumbnail JPEG.")
    ap.add_argument("pdf", help="source PDF, e.g. viewer/assets/books/your.pdf")
    ap.add_argument("output", help="output JPEG, e.g. viewer/assets/thumbs/thumb_lesson2.jpg")
    ap.add_argument("--audio", help="optional MP3 to measure, e.g. viewer/assets/audio/your.mp3")
    ap.add_argument("--width", type=int, default=220, help="thumbnail width in pixels (default 220)")
    args = ap.parse_args()

    pdf = Path(args.pdf)
    out = Path(args.output)
    if not pdf.exists():
        raise SystemExit(f"PDF not found: {pdf}")
    size = render_thumbnail(pdf, out, width=args.width)
    print(f"Wrote {out} ({size / 1024:.1f} KB, {args.width}px wide)")

    print("Add to the lesson's entry in viewer/lessons.json:")
    try:
        rel_out = out.resolve().relative_to(Path.cwd().resolve() / "viewer").as_posix()
        if not rel_out.startswith("assets/"):
            rel_out = "assets/thumbs/" + out.name
        print(f'  "thumbnail": "{rel_out}",')
    except ValueError:
        print(f'  "thumbnail": "assets/thumbs/{out.name}",')
    if args.audio:
        audio = Path(args.audio)
        if not audio.exists():
            raise SystemExit(f"Audio not found: {audio}")
        dur = mp3_duration_seconds(audio.read_bytes())
        if dur is None:
            print("  (could not measure audio duration; omit \"duration\" or fill it manually)")
        else:
            print(f'  "duration": "{fmt_duration(dur)}",')


if __name__ == "__main__":
    main()
