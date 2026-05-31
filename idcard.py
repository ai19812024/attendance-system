"""
idcard.py
---------
ID-card template upload + JSON-driven overlay rendering.

Storage layout
    static/id_templates/
        front.png            ← uploaded by admin
        back.png             ← uploaded by admin
        config.json          ← school info + per-side element list
    static/student_photos/
        <StudentID>.png|.jpg ← optional, picked up by {type: "photo"}

Design goals
    1. Two templates (front + back), each replaceable at runtime
       without touching code.
    2. All overlay positions and styling live in config.json. The
       renderer dispatches by element `type`, so adding new types
       in future (barcode, RFID, magnetic strip, NFC) is a single
       new render function and one entry in `_RENDERERS`.
    3. Print-quality output (300 DPI CR80 = 1011×638) and a multi-page
       A4 PDF for duplex printing.

Security + memory
    * StudentID is whitelisted before it reaches a filename or QR
      payload.
    * Uploaded templates are size-capped, dimension-capped, and
      Pillow-validated (verify() + re-decode) before persisting.
    * Stored under canonical filenames (`front.png`, `back.png`) —
      the upload's filename is ignored, so no path traversal.
    * config.json writes go through a temp-file + os.replace atomic
      swap — interrupted writes never leave a half-written config.
    * Every PIL Image opened is closed in a `finally` block.
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Callable, Optional, Tuple

import qrcode
from PIL import Image, ImageDraw, ImageFont, UnidentifiedImageError

import database

logger = logging.getLogger(__name__)


def _logger() -> logging.Logger:
    """Module logger, lazily created so import order doesn't matter."""
    return logging.getLogger(__name__)


# --- Storage paths ----------------------------------------------------------

_STATIC_DIR:    Path = database.BASE_DIR / "static"
_TEMPLATE_DIR:  Path = _STATIC_DIR / "id_templates"
_PHOTOS_DIR:    Path = _STATIC_DIR / "student_photos"
_CONFIG_PATH:   Path = _TEMPLATE_DIR / "config.json"
_LEGACY_TEMPLATE: Path = _STATIC_DIR / "idcard_template.png"

_TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
_PHOTOS_DIR.mkdir(parents=True, exist_ok=True)


# --- Limits / constants -----------------------------------------------------

MAX_TEMPLATE_BYTES:    int = 5 * 1024 * 1024     # 5 MB per side
MAX_TEMPLATE_DIMENSION:int = 4000                # px on either side
MAX_PHOTO_BYTES:       int = 2 * 1024 * 1024     # 2 MB per student photo
MAX_PHOTO_DIMENSION:   int = 6000                # px on either side
# Hard ceiling on rendered text after `{placeholder}` substitution.
# A malicious / typo'd template like ``{name:>1000000}`` would otherwise
# expand to a 1 MB string and explode font metrics. Plenty of room
# for a 60-char school name + parent info.
MAX_TEXT_AFTER_SUBSTITUTION: int = 240

# Decompression-bomb protection. PIL ships with MAX_IMAGE_PIXELS at
# ~90M; our largest legitimate image is the 4000 px template
# (16M pixels), so we lock the global ceiling just above that and
# rely on per-call dimension checks for the rest. Set ONCE at module
# import; Pillow respects the most recently set value.
Image.MAX_IMAGE_PIXELS = MAX_TEMPLATE_DIMENSION * MAX_TEMPLATE_DIMENSION + 1

ALLOWED_FORMATS: dict[str, str] = {              # PIL.format → file extension
    "PNG":  "png",
    "JPEG": "jpg",
}

# CR80 (standard ID card): 85.6 mm × 54 mm @ 300 DPI = 1011 × 638 px.
CARD_W: int = 1011
CARD_H: int = 638
A4_W:   int = 2480
A4_H:   int = 3508

VALID_SIDES: tuple[str, ...] = ("front", "back")

_STUDENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

# Element types that the renderer currently knows about. To add a new
# kind (barcode, rfid, magstripe, nfc) implement a `_render_<type>`
# function and append it to `_RENDERERS`. No other code change needed.
_KNOWN_ELEMENT_TYPES: frozenset[str] = frozenset((
    "text", "qr", "photo",
))


class TemplateError(ValueError):
    """Raised when a template upload is invalid."""


class CardError(ValueError):
    """Raised when card composition cannot proceed."""


class ConfigError(ValueError):
    """Raised when config.json is malformed."""


# --- Default config ---------------------------------------------------------

DEFAULT_CONFIG: dict = {
    "schema_version": 1,
    "card": {"width": CARD_W, "height": CARD_H, "dpi": 300},
    "school": {
        "name": "",
        "address": "",
    },
    "front": {
        "elements": [
            {
                "type": "text", "value": "{school_name}",
                "x": CARD_W // 2, "y": 50,
                "size": 38, "bold": True, "align": "center",
                "color": [20, 40, 90], "stroke_white": True,
            },
            {
                "type": "photo",
                "x": 60, "y": 160, "width": 200, "height": 260,
            },
            {
                "type": "text", "value": "{name}",
                "x": 300, "y": 200,
                "size": 60, "bold": True, "align": "left",
                "color": [25, 25, 40], "stroke_white": True,
            },
            {
                "type": "text", "value": "Class {class}",
                "x": 300, "y": 300,
                "size": 38, "align": "left",
                "color": [60, 60, 80], "stroke_white": True,
            },
            {
                "type": "text", "value": "ID: {student_id}",
                "x": 300, "y": 380,
                "size": 36, "bold": True, "align": "left",
                "color": [25, 25, 40], "stroke_white": True,
            },
        ],
    },
    "back": {
        "elements": [
            {
                "type": "qr",
                "x": CARD_W // 2, "y": 70,
                "size": 380, "align": "center",
            },
            {
                "type": "text", "value": "Emergency: {parent_name} · {phone}",
                "x": CARD_W // 2, "y": 510,
                "size": 28, "align": "center",
                "color": [25, 25, 40], "stroke_white": True,
            },
            {
                "type": "text", "value": "{school_address}",
                "x": CARD_W // 2, "y": 565,
                "size": 22, "align": "center",
                "color": [80, 80, 110], "stroke_white": True,
            },
        ],
    },
}


# --- Public API: templates --------------------------------------------------

def template_path(side: str) -> Optional[Path]:
    """Return path of installed template for `side`, or None."""
    _validate_side(side)
    for ext in ALLOWED_FORMATS.values():
        p = _TEMPLATE_DIR / f"{side}.{ext}"
        if p.exists():
            return p
    return None


def template_status() -> dict:
    """Per-side status object for the admin UI. Token-safe to render."""
    _maybe_migrate_legacy_template()
    return {
        side: _single_template_status(side)
        for side in VALID_SIDES
    }


def _single_template_status(side: str) -> dict:
    p = template_path(side)
    if p is None:
        return {"installed": False}
    try:
        size = p.stat().st_size
    except OSError:
        size = 0
    width = height = None
    try:
        with Image.open(p) as img:
            width, height = img.size
    except (UnidentifiedImageError, OSError):
        pass
    return {
        "installed": True,
        "filename":  p.name,
        "size_bytes": size,
        "width":  width,
        "height": height,
        "url_path": f"id_templates/{p.name}",
    }


def save_template(side: str, stream, *, filename_hint: str = "") -> Path:
    """Validate + persist a PNG/JPG as the template for `side`."""
    _validate_side(side)
    raw = stream.read(MAX_TEMPLATE_BYTES + 1)
    if not raw:
        raise TemplateError("Uploaded file is empty.")
    if len(raw) > MAX_TEMPLATE_BYTES:
        raise TemplateError(
            f"Template too large (max {MAX_TEMPLATE_BYTES // (1024 * 1024)} MB)."
        )

    try:
        verifier = Image.open(io.BytesIO(raw))
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise TemplateError(
            "Uploaded file is not a recognisable PNG or JPG image."
        ) from exc
    try:
        try:
            verifier.verify()
        except Exception as exc:
            raise TemplateError(
                "Uploaded file is not a valid PNG or JPG image."
            ) from exc
        fmt = (verifier.format or "").upper()
    finally:
        verifier.close()

    if fmt not in ALLOWED_FORMATS:
        raise TemplateError("Only PNG and JPG templates are supported.")

    try:
        img = Image.open(io.BytesIO(raw))
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise TemplateError("Uploaded file failed to decode.") from exc
    try:
        # Force pixel decode now so the MAX_IMAGE_PIXELS guard fires
        # before we touch `img.size`. Catch bomb errors explicitly so
        # we return a friendly TemplateError instead of a 500.
        try:
            img.load()
        except Image.DecompressionBombError as exc:
            raise TemplateError(
                "Template image exceeds the decompression safety limit."
            ) from exc
        if min(img.size) < 1:
            raise TemplateError("Template image has zero size.")
        if max(img.size) > MAX_TEMPLATE_DIMENSION:
            raise TemplateError(
                f"Template is too large "
                f"(max {MAX_TEMPLATE_DIMENSION} px on a side)."
            )
        ext = ALLOWED_FORMATS[fmt]
        # Remove existing variant (e.g. switching front.png → front.jpg).
        for existing_ext in ALLOWED_FORMATS.values():
            old = _TEMPLATE_DIR / f"{side}.{existing_ext}"
            if old.exists():
                try:
                    old.unlink()
                except OSError:
                    pass
        out_path = _TEMPLATE_DIR / f"{side}.{ext}"
        img.save(out_path, format=fmt)
        return out_path
    finally:
        img.close()


# --- Public API: config -----------------------------------------------------

def load_config() -> dict:
    """
    Read config.json, falling back to DEFAULT_CONFIG on any failure
    (missing file, unreadable, malformed JSON, schema invalid).

    This function NEVER raises — the design principle is "liberal in
    what you accept on read, strict on write" so a typo in a manually
    edited config can't take the rendering pipeline offline. The
    save_config() path, by contrast, validates and rejects bad input.
    Failures are logged so the admin can spot them in the server log.
    """
    if not _CONFIG_PATH.exists():
        return _deep_copy_json(DEFAULT_CONFIG)
    try:
        with _CONFIG_PATH.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return _validate_config(data)
    except (OSError, json.JSONDecodeError, ConfigError) as exc:
        _logger().warning(
            "id_templates/config.json invalid (%s); "
            "falling back to defaults.", exc,
        )
        return _deep_copy_json(DEFAULT_CONFIG)


def save_config(config: dict) -> None:
    """Validate + atomically persist a config dict to config.json."""
    validated = _validate_config(config)
    payload = json.dumps(validated, indent=2, ensure_ascii=False)
    fd, tmp_name = tempfile.mkstemp(
        prefix="config-", suffix=".json.tmp", dir=str(_TEMPLATE_DIR),
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(payload)
        os.replace(tmp_name, _CONFIG_PATH)
    except Exception:
        # Clean up the temp file on failure.
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def update_school_info(name: str, address: str) -> dict:
    """
    Persist the school name + address to BOTH stores:

    1. ``static/id_templates/config.json`` — used to render the
       overlay on physical ID cards.
    2. The Settings sheet inside the active workbook — used by
       ``/api/v1/tenant`` to power the sidebar, dashboard greeting,
       and parent portal salutation.

    Keeping them in sync means the operator can rename the school from
    EITHER the legacy /admin "Save School Info" form or the Next.js
    /settings card and see the change reflected everywhere.
    """
    clean_name    = (name or "").strip()[:80]
    clean_address = (address or "").strip()[:200]

    cfg = load_config()
    cfg["school"]["name"]    = clean_name
    cfg["school"]["address"] = clean_address
    save_config(cfg)

    # Mirror into the year-scoped Settings sheet so the v2 frontend
    # picks it up on the next /api/v1/tenant refresh. Best-effort —
    # if the sheet write fails (e.g. workbook locked) we still keep
    # the config.json change so ID-card rendering isn't blocked.
    try:
        database.set_setting("SchoolName",    clean_name)
        database.set_setting("SchoolAddress", clean_address)
    except Exception:
        logger.warning(
            "update_school_info: Settings-sheet sync failed; "
            "config.json still updated. Re-save from /settings if "
            "the sidebar doesn't refresh.",
            exc_info=True,
        )

    return cfg


# --- Public API: rendering --------------------------------------------------

def render_front_png(student: dict) -> bytes:
    """Render the FRONT side as PNG bytes."""
    return _render_side("front", student)


def render_back_png(student: dict) -> bytes:
    """Render the BACK side as PNG bytes."""
    return _render_side("back", student)


def render_print_pdf(student: dict) -> bytes:
    """A4 multi-page PDF: page 1 = front, page 2 = back, 300 DPI."""
    front = render_front_png(student)
    back  = render_back_png(student)

    front_card = Image.open(io.BytesIO(front))
    back_card  = Image.open(io.BytesIO(back))
    try:
        page1 = _compose_a4_page(front_card)
        try:
            page2 = _compose_a4_page(back_card)
            try:
                buf = io.BytesIO()
                page1.save(
                    buf, format="PDF", save_all=True,
                    append_images=[page2], resolution=300.0,
                )
                return buf.getvalue()
            finally:
                page2.close()
        finally:
            page1.close()
    finally:
        front_card.close()
        back_card.close()


# --- Internal: side renderer + element dispatch -----------------------------

def _render_side(side: str, student: dict) -> bytes:
    _validate_side(side)
    sid = _require_valid_id(student.get("StudentID", ""))

    config = load_config()
    canvas = _open_card_canvas(side)
    try:
        ctx = _build_substitution_ctx(student, config)
        for element in config[side]["elements"]:
            renderer = _RENDERERS.get(element.get("type"))
            if renderer is None:
                # Unknown element types are skipped, not fatal — lets a
                # forward-compatible config be tested without a code
                # bump.
                continue
            renderer(canvas, element, student, ctx, sid)
        return _png_bytes(canvas)
    finally:
        canvas.close()


def _build_substitution_ctx(student: dict, config: dict) -> "_DefaultDict":
    """Build the variable map used by `{name}` style placeholders."""
    return _DefaultDict({
        "name":           (student.get("Name")           or "").strip(),
        "class":          (student.get("Class")          or "").strip(),
        "student_id":     (student.get("StudentID")      or "").strip(),
        "parent_name":    (student.get("ParentName")     or "").strip(),
        "phone":          (student.get("Phone")          or "").strip(),
        "dob":            (student.get("DateOfBirth")    or "").strip()
                          if student.get("DateOfBirth") else "",
        "parent_email":   (student.get("ParentEmail")    or "").strip(),
        "school_name":    (config.get("school", {}).get("name")    or "").strip(),
        "school_address": (config.get("school", {}).get("address") or "").strip(),
    })


# --- Element renderers ------------------------------------------------------

def _render_text(canvas, element, student, ctx, sid):
    raw_value = str(element.get("value", ""))
    # `format_map` is necessary to support `{name}` substitutions, but
    # it accepts arbitrary format-spec syntax (`{name:>1000000}`) that
    # can explode strings. We disarm that two ways:
    #   1. The raw template is capped to the same hard ceiling (any
    #      runaway spec would have to fit inside the field anyway).
    #   2. The post-substitution string is truncated again, defensively.
    if len(raw_value) > MAX_TEXT_AFTER_SUBSTITUTION:
        raw_value = raw_value[:MAX_TEXT_AFTER_SUBSTITUTION]
    try:
        text = raw_value.format_map(ctx)
    except (KeyError, IndexError, ValueError):
        text = raw_value
    if len(text) > MAX_TEXT_AFTER_SUBSTITUTION:
        text = text[: MAX_TEXT_AFTER_SUBSTITUTION - 1] + "…"
    if not text:
        return
    size = int(element.get("size", 28))
    bold = bool(element.get("bold", False))
    align = element.get("align", "left")
    fill = _coerce_color(element.get("color"), default=(25, 25, 40))
    stroke_white = bool(element.get("stroke_white", False))

    font = _load_font(size, bold=bold)
    draw = ImageDraw.Draw(canvas)
    bbox = draw.textbbox((0, 0), text, font=font)
    w = bbox[2] - bbox[0]
    h = bbox[3] - bbox[1]
    x = int(element.get("x", 0))
    y = int(element.get("y", 0))
    if align == "center":
        x -= w // 2
    elif align == "right":
        x -= w
    kwargs: dict = {"font": font, "fill": fill}
    if stroke_white:
        kwargs.update(stroke_fill=(255, 255, 255), stroke_width=2)
    draw.text((x, y), text, **kwargs)


def _render_qr(canvas, element, student, ctx, sid):
    size = int(element.get("size", 360))
    align = element.get("align", "center")
    x = int(element.get("x", 0))
    y = int(element.get("y", 0))
    if align == "center":
        x -= size // 2
    elif align == "right":
        x -= size

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10, border=1,
    )
    qr.add_data(sid)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").convert("RGB")
    try:
        img = img.resize((size, size), Image.NEAREST)
        # White backing for guaranteed scanability over busy templates.
        pad = 12
        box = Image.new("RGB",
                        (size + 2 * pad, size + 2 * pad),
                        (255, 255, 255))
        try:
            canvas.paste(box, (x - pad, y - pad))
        finally:
            box.close()
        canvas.paste(img, (x, y))
    finally:
        img.close()


def _render_photo(canvas, element, student, ctx, sid):
    width  = int(element.get("width",  200))
    height = int(element.get("height", 260))
    x = int(element.get("x", 0))
    y = int(element.get("y", 0))

    photo = _find_student_photo(sid)
    if photo is not None and _photo_is_safe(photo):
        try:
            with Image.open(photo) as src:
                src.load()  # force decode under MAX_IMAGE_PIXELS guard
                src = src.convert("RGB")
                if src.width < 1 or src.height < 1:
                    raise OSError("zero-dim photo")
                if (src.width > MAX_PHOTO_DIMENSION
                        or src.height > MAX_PHOTO_DIMENSION):
                    raise OSError("photo too large")
                # Cover-fit + center crop into target rect.
                src_ratio = src.width / src.height
                tgt_ratio = width / height
                if src_ratio > tgt_ratio:
                    new_h = height
                    new_w = max(1, int(src.width * (height / src.height)))
                else:
                    new_w = width
                    new_h = max(1, int(src.height * (width / src.width)))
                resized = src.resize((new_w, new_h), Image.LANCZOS)
                try:
                    crop_x = (new_w - width) // 2
                    crop_y = (new_h - height) // 2
                    cropped = resized.crop(
                        (crop_x, crop_y, crop_x + width, crop_y + height)
                    )
                    try:
                        canvas.paste(cropped, (x, y))
                    finally:
                        cropped.close()
                finally:
                    resized.close()
            return
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
            _logger().warning("Skipping unreadable photo for %s", sid)
            # fall through to placeholder

    # Placeholder: rounded-rect-ish frame + simple silhouette icon.
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((x, y, x + width, y + height),
                   outline=(110, 120, 140), width=3, fill=(245, 247, 252))
    # Head circle
    head_r = int(min(width, height) * 0.18)
    cx = x + width // 2
    cy = y + int(height * 0.38)
    draw.ellipse((cx - head_r, cy - head_r, cx + head_r, cy + head_r),
                 fill=(170, 180, 200))
    # Shoulders
    sh_w = int(width * 0.7)
    sh_top = y + int(height * 0.62)
    sh_h = int(height * 0.5)
    draw.ellipse(
        (cx - sh_w // 2, sh_top, cx + sh_w // 2, sh_top + sh_h),
        fill=(170, 180, 200),
    )
    # "Photo" label
    label_font = _load_font(20)
    draw.text((x + 10, y + height - 28), "Photo",
              font=label_font, fill=(110, 120, 140))


# Dispatch table — adding RFID/barcode/magstripe/NFC later means
# implementing a function with the same signature and registering it
# here. No other code changes.
_RENDERERS: dict[str, Callable] = {
    "text":  _render_text,
    "qr":    _render_qr,
    "photo": _render_photo,
}


# --- Validation -------------------------------------------------------------

def _validate_config(data: Any) -> dict:
    if not isinstance(data, dict):
        raise ConfigError("config.json root must be an object.")

    out = _deep_copy_json(DEFAULT_CONFIG)
    if data.get("schema_version") not in (None, 1):
        raise ConfigError(
            "Unsupported schema_version (only 1 is recognised)."
        )

    school = data.get("school")
    if isinstance(school, dict):
        out["school"]["name"]    = str(school.get("name",    "")).strip()[:80]
        out["school"]["address"] = str(school.get("address", "")).strip()[:200]

    card = data.get("card")
    if isinstance(card, dict):
        out["card"]["width"]  = _coerce_pos_int(card.get("width"),  CARD_W)
        out["card"]["height"] = _coerce_pos_int(card.get("height"), CARD_H)
        out["card"]["dpi"]    = _coerce_pos_int(card.get("dpi"),    300)

    for side in VALID_SIDES:
        block = data.get(side)
        if not isinstance(block, dict):
            continue
        elements = block.get("elements")
        if not isinstance(elements, list):
            raise ConfigError(f"{side}.elements must be a list.")
        cleaned: list[dict] = []
        for idx, el in enumerate(elements):
            cleaned.append(_validate_element(el, side, idx))
        out[side]["elements"] = cleaned
    return out


def _validate_element(el, side: str, idx: int) -> dict:
    if not isinstance(el, dict):
        raise ConfigError(
            f"{side}.elements[{idx}] must be an object."
        )
    t = el.get("type")
    if not isinstance(t, str) or not t:
        raise ConfigError(
            f"{side}.elements[{idx}].type is missing."
        )
    # Unknown types are tolerated — they'll be skipped at render time
    # so a forward-compat config never breaks the page. We only flag
    # malformed coords / sizes here.
    out = dict(el)
    for k in ("x", "y"):
        if k in out:
            out[k] = _coerce_int(out[k], default=0)
    if t == "text":
        out["size"] = _coerce_pos_int(out.get("size"), 28)
        if "value" not in out or not isinstance(out["value"], str):
            raise ConfigError(
                f"{side}.elements[{idx}] (text) needs a string `value`."
            )
    elif t == "qr":
        out["size"] = _coerce_pos_int(out.get("size"), 360)
    elif t == "photo":
        out["width"]  = _coerce_pos_int(out.get("width"),  200)
        out["height"] = _coerce_pos_int(out.get("height"), 260)
    return out


def _coerce_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _coerce_pos_int(value, default: int) -> int:
    n = _coerce_int(value, default)
    return n if n > 0 else default


def _coerce_color(value, default=(25, 25, 40)) -> Tuple[int, int, int]:
    if isinstance(value, (list, tuple)) and len(value) == 3:
        try:
            return (int(value[0]) & 255, int(value[1]) & 255, int(value[2]) & 255)
        except (TypeError, ValueError):
            pass
    return default


def _validate_side(side: str) -> None:
    if side not in VALID_SIDES:
        raise TemplateError(
            f"Invalid side: {side!r}. Must be 'front' or 'back'."
        )


# --- Migration --------------------------------------------------------------

def _maybe_migrate_legacy_template() -> None:
    """
    Phase-5 left a single template at static/idcard_template.png. If
    that file still exists and the new id_templates/ dir has no front
    yet, copy the legacy file in as front.png. We do NOT silently
    promote it to back — that's the admin's call.
    """
    if not _LEGACY_TEMPLATE.exists():
        return
    if template_path("front") is not None:
        return
    target = _TEMPLATE_DIR / "front.png"
    try:
        # Re-encode through PIL so we never persist bytes we haven't
        # verified.
        with Image.open(_LEGACY_TEMPLATE) as src:
            src = src.convert("RGB")
            src.save(target, format="PNG")
    except (UnidentifiedImageError, OSError):
        return  # leave the legacy file alone, admin will re-upload


# --- Misc helpers -----------------------------------------------------------

class _DefaultDict(dict):
    """dict that returns "" for missing format_map keys."""
    def __missing__(self, key):
        return ""


def _open_card_canvas(side: str) -> Image.Image:
    """Fresh card-sized canvas pre-filled with the template for `side`."""
    tpl = template_path(side)
    if tpl is None:
        raise CardError(
            f"No {side} ID-card template uploaded. "
            f"Visit Admin → ID Card to upload one."
        )
    bg = Image.new("RGB", (CARD_W, CARD_H), (255, 255, 255))
    try:
        with Image.open(tpl) as src:
            # Force decoding while MAX_IMAGE_PIXELS guard is active —
            # without an explicit load() PIL may defer decoding and
            # bypass the cap.
            src.load()
            src = src.convert("RGB")
            if src.width < 1 or src.height < 1:
                raise CardError(f"{side} template has zero-size image.")
            scale = min(CARD_W / src.width, CARD_H / src.height)
            new_w = max(1, int(src.width * scale))
            new_h = max(1, int(src.height * scale))
            resized = src.resize((new_w, new_h), Image.LANCZOS)
            try:
                bg.paste(resized,
                         ((CARD_W - new_w) // 2,
                          (CARD_H - new_h) // 2))
            finally:
                resized.close()
    except CardError:
        bg.close()
        raise
    except Image.DecompressionBombError as exc:
        bg.close()
        raise CardError(f"{side} template exceeds decompression limits.") from exc
    except Exception:
        bg.close()
        raise
    return bg


def _compose_a4_page(card_img: Image.Image) -> Image.Image:
    page = Image.new("RGB", (A4_W, A4_H), (255, 255, 255))
    cx = (A4_W - card_img.width) // 2
    cy = (A4_H - card_img.height) // 2
    page.paste(card_img, (cx, cy))
    return page


def _find_student_photo(sid: str) -> Optional[Path]:
    """Return path to <StudentID>.{png,jpg,jpeg} in static/student_photos."""
    if not _STUDENT_ID_RE.match(sid):
        return None
    for ext in ("png", "jpg", "jpeg"):
        p = _PHOTOS_DIR / f"{sid}.{ext}"
        if p.exists():
            # Refuse to traverse outside the configured photos dir even
            # if a symlink farm tried to redirect us. `resolve` collapses
            # `..` and symlinks; the relative_to() raises ValueError on
            # escape, which we treat as "no photo".
            try:
                p.resolve().relative_to(_PHOTOS_DIR.resolve())
            except (ValueError, OSError):
                return None
            return p
    return None


def _photo_is_safe(path: Path) -> bool:
    """Cheap pre-decode size check before handing bytes to PIL."""
    try:
        if path.stat().st_size > MAX_PHOTO_BYTES:
            return False
    except OSError:
        return False
    return True


def _require_valid_id(sid) -> str:
    sid = str(sid or "").strip()
    if not _STUDENT_ID_RE.match(sid):
        raise CardError("Invalid StudentID for ID card.")
    return sid


def _png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def _load_font(size: int, *, bold: bool = False):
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


def _deep_copy_json(value):
    return json.loads(json.dumps(value))
