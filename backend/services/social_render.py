"""Social Studio rendering: Pillow slides and an ffmpeg slideshow for reels.

Never touches the Playwright browser thread. Images are 1080x1350 (4:5 portrait,
the IG feed maximum); reels are 1080x1920 H.264/AAC MP4, 4 s per slide (<60 s).
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FEED_SIZE = (1080, 1350)
REEL_SIZE = (1080, 1920)
SECONDS_PER_SLIDE = 4
MAX_REEL_SECONDS = 59

BG = (14, 16, 18)
SURFACE = (29, 33, 37)
TEXT = (240, 240, 242)
MUTED = (150, 156, 166)
ACCENT = (168, 85, 247)      # #A855F7

_BOLD = [
    "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/TTF/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]
_REGULAR = [
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/TTF/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]


class RenderError(Exception):
    pass


def _font(size: int, bold: bool = True):
    for path in (_BOLD if bold else _REGULAR):
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)   # Pillow >= 10.1


def wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    lines: list[str] = []
    for para in (text or "").split("\n"):
        words, cur = para.split(), ""
        if not words:
            lines.append("")
            continue
        for w in words:
            # Hard-break words wider than the line (URLs, long identifiers).
            while draw.textlength(w, font=font) > max_width and len(w) > 1:
                cut = len(w)
                while cut > 1 and draw.textlength(w[:cut], font=font) > max_width:
                    cut -= 1
                if cur:
                    lines.append(cur)
                    cur = ""
                lines.append(w[:cut])
                w = w[cut:]
            trial = f"{cur} {w}".strip()
            if draw.textlength(trial, font=font) <= max_width:
                cur = trial
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
    return lines


def _fit(draw, text, max_width, max_height, start=84, minimum=34):
    """Largest font size whose wrapped text fits the box."""
    size = start
    while size >= minimum:
        font = _font(size)
        lines = wrap_text(draw, text, font, max_width)
        line_h = int(size * 1.3)
        if line_h * len(lines) <= max_height:
            return font, lines, line_h
        size -= 4
    font = _font(minimum)
    lines = wrap_text(draw, text, font, max_width)
    line_h = int(minimum * 1.3)
    keep = max(1, max_height // line_h)
    if len(lines) > keep:
        lines = lines[:keep]
        lines[-1] = lines[-1].rstrip()[:-1] + "…"
    return font, lines, line_h


def render_slide(text: str, index: int, total: int, size=FEED_SIZE, footer: str = "") -> Image.Image:
    w, h = size
    img = Image.new("RGB", size, BG)
    d = ImageDraw.Draw(img)
    pad = 96
    # Accent bar + counter
    d.rectangle([pad, pad, pad + 120, pad + 12], fill=ACCENT)
    if total > 1:
        d.text((w - pad, pad - 6), f"{index}/{total}", font=_font(36, bold=False), fill=MUTED, anchor="ra")
    # Body text, vertically centred in the content box
    top, bottom = pad + 80, h - pad - 90
    font, lines, line_h = _fit(d, text, w - 2 * pad, bottom - top)
    block_h = line_h * len(lines)
    y = top + max(0, (bottom - top - block_h) // 2)
    for i, line in enumerate(lines):
        d.text((pad, y + i * line_h), line, font=font, fill=TEXT)
    # Footer rule
    d.line([pad, h - pad - 40, w - pad, h - pad - 40], fill=SURFACE, width=3)
    if footer:
        d.text((pad, h - pad - 20), footer[:60], font=_font(30, bold=False), fill=MUTED)
    if index < total and size == FEED_SIZE:
        d.text((w - pad, h - pad - 20), "swipe →", font=_font(30, bold=False), fill=ACCENT, anchor="ra")
    return img


def render_images(slides: list[str], out_dir: Path, size=FEED_SIZE, footer: str = "") -> list[str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    names = []
    for i, text in enumerate(slides, 1):
        name = f"slide_{i}.png" if size == FEED_SIZE else f"reel_frame_{i}.png"
        render_slide(text, i, len(slides), size=size, footer=footer).save(out_dir / name, "PNG", optimize=True)
        names.append(name)
    return names


def ffmpeg_path() -> str | None:
    return shutil.which("ffmpeg")


def render_reel(slides: list[str], out_dir: Path, footer: str = "", runner=subprocess.run) -> list[str]:
    """Return [video, cover]. Raises RenderError if ffmpeg is missing or fails."""
    ff = ffmpeg_path()
    if not ff:
        raise RenderError("ffmpeg is not installed on the server, so reels can't be rendered. "
                          "Install ffmpeg (e.g. `sudo pacman -S ffmpeg` / `sudo apt install ffmpeg`) "
                          "or choose an image or carousel post.")
    slides = slides[: MAX_REEL_SECONDS // SECONDS_PER_SLIDE]
    frames = render_images(slides, out_dir, size=REEL_SIZE, footer=footer)
    duration = SECONDS_PER_SLIDE * len(frames)
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, dir=out_dir) as f:
        for name in frames:
            f.write(f"file '{(out_dir / name).as_posix()}'\nduration {SECONDS_PER_SLIDE}\n")
        f.write(f"file '{(out_dir / frames[-1]).as_posix()}'\n")   # concat demuxer quirk
        list_path = f.name
    video = out_dir / "reel.mp4"
    cmd = [ff, "-y", "-loglevel", "error",
           "-f", "concat", "-safe", "0", "-i", list_path,
           "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
           "-t", str(duration), "-vf", "fps=30,format=yuv420p",
           "-c:v", "libx264", "-profile:v", "high", "-preset", "veryfast", "-crf", "23",
           "-c:a", "aac", "-b:a", "128k", "-shortest", "-movflags", "+faststart", str(video)]
    try:
        proc = runner(cmd, capture_output=True, text=True, timeout=180, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise RenderError("ffmpeg timed out while rendering the reel.")
    finally:
        Path(list_path).unlink(missing_ok=True)
    if proc.returncode != 0 or not video.exists():
        raise RenderError(f"ffmpeg failed: {(proc.stderr or '').strip()[-300:] or 'unknown error'}")
    return ["reel.mp4", frames[0]]
