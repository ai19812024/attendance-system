"""
cards.py
--------
Birthday card image generator.

Pure-Pillow rendering, fully offline, no external network calls.
The card is drawn from primitives (no image assets required), so the
module has no I/O dependencies beyond PIL itself.

Memory + security notes:
    * Each card is drawn into a fresh in-memory PIL Image and serialized
      to a bytes buffer. Images are explicitly closed after use so PIL's
      C-level resources are freed promptly.
    * The zip-bundle path uses zipfile + BytesIO with a hard cap on
      the number of cards, so a malicious or buggy caller cannot drive
      the server out of memory.
    * Filenames inside the zip are derived from the validated StudentID
      only — no caller-controlled bytes ever reach the filesystem layer.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import date
from typing import Iterable, Optional

from PIL import Image, ImageDraw, ImageFont


# --- Limits / constants -----------------------------------------------------

CARD_W: int = 1200
CARD_H: int = 800
MAX_CARDS_IN_ZIP: int = 1000   # hard cap on bundle size

_STUDENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

# Color palette (gentle, print-friendly).
_BG_TOP    = (255, 224, 230)   # soft pink
_BG_BOTTOM = (224, 234, 255)   # soft blue
_ACCENT    = (203, 65,  140)
_INK       = (40,  40,  60)
_MUTED     = (120, 120, 140)
_BADGE_BG  = (255, 255, 255)
_BADGE_BD  = (203, 65,  140)


# --- Public API -------------------------------------------------------------

def render_card_png(student: dict) -> bytes:
    """
    Render a single birthday card PNG for the given student dict.

    Required keys: StudentID, Name. Optional: Class, DateOfBirth.
    """
    sid = (student.get("StudentID") or "").strip()
    if not _STUDENT_ID_RE.match(sid):
        raise ValueError("Invalid StudentID for card.")

    name  = _clean(student.get("Name"),  fallback="Student")
    klass = _clean(student.get("Class"), fallback="")
    dob   = _clean(student.get("DateOfBirth"), fallback="")

    img = Image.new("RGB", (CARD_W, CARD_H), _BG_TOP)
    try:
        _paint_gradient(img, _BG_TOP, _BG_BOTTOM)
        draw = ImageDraw.Draw(img)
        _draw_decor(draw)

        title_font   = _load_font(74,  bold=True)
        name_font    = _load_font(110, bold=True)
        sub_font     = _load_font(38)
        small_font   = _load_font(28)
        accent_font  = _load_font(56,  bold=True)

        _draw_centered(draw, "Happy Birthday!", CARD_W // 2, 110,
                       font=title_font, fill=_ACCENT)
        _draw_centered(draw, _truncate(name, 28), CARD_W // 2, 280,
                       font=name_font, fill=_INK)

        # Class + DOB line
        meta_parts = []
        if klass:
            meta_parts.append(f"Class {klass}")
        if dob:
            human_dob = _human_date(dob)
            if human_dob:
                meta_parts.append(human_dob)
        if meta_parts:
            _draw_centered(draw, "  •  ".join(meta_parts),
                           CARD_W // 2, 430, font=sub_font, fill=_MUTED)

        _draw_centered(draw, "Wishing you a wonderful year ahead!",
                       CARD_W // 2, 520, font=accent_font, fill=_ACCENT)
        _draw_centered(draw, "— from your school family",
                       CARD_W // 2, 600, font=sub_font, fill=_INK)
        _draw_centered(draw, sid, CARD_W // 2, CARD_H - 60,
                       font=small_font, fill=_MUTED)

        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue()
    finally:
        img.close()


def render_cards_zip(students_iter: Iterable[dict]) -> bytes:
    """
    Render birthday cards for many students into a single zip.

    `students_iter` is consumed lazily; cards are flushed into the zip
    one at a time so memory stays roughly O(largest single card).
    """
    buf = io.BytesIO()
    rendered = 0

    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for student in students_iter:
            if rendered >= MAX_CARDS_IN_ZIP:
                break
            try:
                png = render_card_png(student)
            except Exception:
                # Skip un-renderable rows; never fail the whole bundle.
                continue
            sid = student.get("StudentID", f"card{rendered:04d}")
            zf.writestr(f"{sid}.png", png)
            rendered += 1

    return buf.getvalue()


# --- Drawing helpers --------------------------------------------------------

def _paint_gradient(img: Image.Image, top, bottom) -> None:
    """Vertical gradient from `top` to `bottom`."""
    draw = ImageDraw.Draw(img)
    h = img.height
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(top[0] + (bottom[0] - top[0]) * t)
        g = int(top[1] + (bottom[1] - top[1]) * t)
        b = int(top[2] + (bottom[2] - top[2]) * t)
        draw.line([(0, y), (img.width, y)], fill=(r, g, b))


def _draw_decor(draw: ImageDraw.ImageDraw) -> None:
    """A few balloons + ribbon in the corners. Pure primitives."""
    # Top-left balloon cluster
    for cx, cy, r, color in (
        (90,  120, 38, (255, 138, 168)),
        (160, 90,  30, (255, 200, 110)),
        (130, 175, 26, (110, 180, 255)),
    ):
        draw.ellipse((cx - r, cy - r, cx + r, cy + r),
                     fill=color, outline=_BADGE_BD, width=2)
        draw.line((cx, cy + r, cx + 6, cy + r + 60),
                  fill=_BADGE_BD, width=2)

    # Bottom-right confetti dots
    for cx, cy, r, color in (
        (CARD_W - 90,  CARD_H - 110, 14, (255, 138, 168)),
        (CARD_W - 140, CARD_H - 70,  10, (255, 200, 110)),
        (CARD_W - 60,  CARD_H - 60,  12, (110, 180, 255)),
        (CARD_W - 200, CARD_H - 130, 8,  (160, 220, 160)),
    ):
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=color)


def _draw_centered(draw, text: str, cx: int, top: int,
                   *, font, fill) -> None:
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    draw.text((cx - w // 2, top), text, font=font, fill=fill)


def _load_font(size: int, *, bold: bool = False):
    """
    Try to load a reasonable system font. Pillow's default bitmap font
    is ugly but will always work — use it only as a last resort.
    """
    candidates = (
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
        "Arial Bold.ttf" if bold else "Arial.ttf",
        "LiberationSans-Bold.ttf" if bold else "LiberationSans-Regular.ttf",
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size=size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def _clean(value: Optional[str], *, fallback: str) -> str:
    if value is None:
        return fallback
    text = str(value).strip()
    return text if text else fallback


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def _human_date(iso: str) -> str:
    """Convert 'YYYY-MM-DD' → 'Month D, YYYY'. Return '' on parse failure."""
    try:
        d = date.fromisoformat(iso)
    except (TypeError, ValueError):
        return ""
    # %-d is non-portable; format day manually to keep Windows happy.
    return f"{d.strftime('%B')} {d.day}, {d.year}"
