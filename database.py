"""
database.py
-----------
Excel-backed storage for the Smart Attendance System.

Phase 10 introduced multi-year workbooks. Each academic year lives in
its own .xlsx file (e.g. ``attendance_2025_2026.xlsx``); a small
pointer file ``active_year.txt`` records which one the running app
should read and write. The legacy single-file
``attendance_system.xlsx`` is treated as the default when no pointer
is set, so existing installations keep working without migration.

Schema (Students sheet) is now 16 columns, see STUDENTS_HEADERS below.
A third sheet — Settings — stores per-year metadata (academic year
name, creation timestamp, carried-forward count, etc.).

Design notes:
    * openpyxl directly for schema setup. No pandas dependency.
    * A module-level threading.Lock guards all writes so concurrent
      Flask request threads cannot corrupt the active workbook.
    * Headers declared once as constants so every reader/writer
      agrees on column order.
    * All path resolution goes through get_db_path() — there is no
      module-level ``DB_PATH`` constant any more, so switching the
      active year takes effect on the very next request.
"""

from __future__ import annotations

import datetime as _dt
import os
import re
import threading
from pathlib import Path
from typing import Iterable, Optional

from openpyxl import Workbook, load_workbook


# --- Configuration ----------------------------------------------------------

# Resolve everything relative to this file so cwd doesn't matter.
BASE_DIR: Path = Path(__file__).resolve().parent

# Sheet names + headers.
STUDENTS_SHEET:         str = "Students"
ATTENDANCE_SHEET:       str = "Attendance"
SETTINGS_SHEET:         str = "Settings"
ABSENCES_SHEET:         str = "Absences"          # Phase 12 (v2.3)
ABSENCE_EVENTS_SHEET:   str = "AbsenceEvents"     # Phase 12 (v2.3)
CALENDAR_SHEET:         str = "Calendar"          # v3.5 — holidays + working-day overrides

STUDENTS_HEADERS: tuple[str, ...] = (
    # Core (since Phase 1)
    "StudentID",
    "Name",
    "Class",
    "ParentName",
    "Phone",
    "Barcode",
    # Phase 4a
    "DateOfBirth",       # ISO YYYY-MM-DD; optional.
    # Phase 5
    "ParentEmail",       # Optional.
    # Phase 6 — structured mailing address
    "AddressLine1",      # Street + number
    "AddressLine2",      # Optional second street line
    "ApartmentNumber",   # Optional unit/apt/suite
    "City",
    "State",
    "ZipCode",
    "Country",
    # Phase 9 — re-enrollment flag (Yes / No)
    "EnrolledNextYear",
)

# Older shapes the migrator knows about (documentation only).
LEGACY_PARENT_ADDRESS_HEADER: str = "ParentAddress"

ATTENDANCE_HEADERS: tuple[str, ...] = (
    "StudentID", "Name", "Class", "Date", "Time", "Status",
)

SETTINGS_HEADERS: tuple[str, ...] = ("Key", "Value")

# Absence cases — CRM-style. Status enum: requested|approved|denied|expired.
ABSENCES_HEADERS: tuple[str, ...] = (
    "AbsenceID",       # ULID-like string, primary key
    "StudentID",
    "StartDate",       # ISO YYYY-MM-DD
    "EndDate",         # ISO YYYY-MM-DD or "" (open-ended)
    "Status",          # requested | approved | denied | expired
    "ReasonCode",      # illness | family | sport | religious | other
    "ReasonText",      # free text, <=500 chars
    "CreatedAt",       # ISO 8601
    "CreatedBy",       # user.id
    "DecidedAt",       # ISO 8601 or ""
    "DecidedBy",       # user.id or ""
)

# Append-only event log per absence — drives the drawer's timeline.
CALENDAR_HEADERS: tuple[str, ...] = (
    "Date",        # ISO date YYYY-MM-DD — UNIQUE within the sheet
    "Kind",        # "holiday" | "working" (override forces working day)
    "Label",       # free-text reason ("Diwali", "Make-up day", ...)
    "CreatedAt",   # ISO timestamp
    "CreatedBy",   # user email or "system"
)

ABSENCE_EVENTS_HEADERS: tuple[str, ...] = (
    "EventID",
    "AbsenceID",
    "At",              # ISO 8601 timestamp
    "ActorID",         # user.id
    "ActorName",       # snapshot of display name at the time
    "Kind",            # created | status_changed | note_added
    "Payload",         # JSON string with kind-specific fields
)

# Phase 10 — multi-year filesystem layout.
_LEGACY_FILENAME:  str  = "attendance_system.xlsx"
_LEGACY_DB:        Path = BASE_DIR / _LEGACY_FILENAME
_ACTIVE_YEAR_FILE: Path = BASE_DIR / "active_year.txt"

# Year-file filename: attendance_<start>_<end>.xlsx
_YEAR_FILENAME_RE: re.Pattern = re.compile(
    r"^attendance_(\d{4})_(\d{4})\.xlsx$"
)
_YEAR_NAME_RE:     re.Pattern = re.compile(r"^(\d{4})-(\d{4})$")

# A single lock for all workbook writes. Excel files cannot be safely
# written from multiple threads at once.
_db_lock = threading.Lock()


# --- Errors -----------------------------------------------------------------

class YearError(ValueError):
    """Raised when an academic year input is invalid."""


# --- Branding (logo) --------------------------------------------------------
#
# Logos live under <project>/branding/ so they survive academic-year
# switches (the workbook changes, branding doesn't). The directory is
# created lazily on first write.

BRANDING_DIR: Path = BASE_DIR / "branding"
# Allowed file types the upload endpoint will accept. Restricted to the
# raster + vector formats every browser can render inline.
ALLOWED_LOGO_EXTS: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".svg", ".webp")
# Max upload size — well below "denial-of-service via giant upload".
LOGO_MAX_BYTES: int = 4 * 1024 * 1024     # 4 MB


def get_logo_path() -> Optional[Path]:
    """
    Return the active logo file, or None if no logo has been uploaded
    yet. Each call probes the filesystem — there's no caching, so a
    fresh upload is visible to the next request.
    """
    if not BRANDING_DIR.exists():
        return None
    for ext in ALLOWED_LOGO_EXTS:
        candidate = BRANDING_DIR / f"logo{ext}"
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def save_logo(payload: bytes, extension: str) -> Path:
    """
    Persist a logo upload to branding/logo.<ext>. Removes any
    previously stored logo so we never keep stale formats alongside
    each other. Returns the resolved path.
    """
    ext = extension.lower().lstrip(".")
    if "." + ext not in ALLOWED_LOGO_EXTS:
        raise ValueError(
            f"Logo extension {ext!r} not allowed. "
            f"Use one of: {', '.join(e.lstrip('.') for e in ALLOWED_LOGO_EXTS)}."
        )
    if not payload:
        raise ValueError("Logo payload is empty.")
    if len(payload) > LOGO_MAX_BYTES:
        raise ValueError(
            f"Logo too large ({len(payload)} bytes). "
            f"Max is {LOGO_MAX_BYTES} bytes."
        )
    BRANDING_DIR.mkdir(parents=True, exist_ok=True)
    # Clear out any previously stored logo so only one canonical file
    # exists in the directory.
    for prev in BRANDING_DIR.glob("logo.*"):
        try:
            prev.unlink()
        except OSError:
            pass
    target = BRANDING_DIR / f"logo.{ext}"
    tmp    = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(payload)
    os.replace(tmp, target)
    return target


def clear_logo() -> bool:
    """Remove the current logo if one exists. Returns True iff a file was deleted."""
    p = get_logo_path()
    if p is None:
        return False
    try:
        p.unlink()
        return True
    except OSError:
        return False


# --- Branding (hero image / login-page backdrop) ----------------------------
#
# Hero image is the large photographic backdrop rendered on the left rail
# of the login screen. Unlike the logo it is photo-sized, so the limit
# is bumped and SVG is excluded (raster photos only).
#
# File lives at branding/hero.<ext> next to the logo so a single backup
# of the branding/ directory captures both.

ALLOWED_HERO_EXTS: tuple[str, ...] = (".png", ".jpg", ".jpeg", ".webp")
HERO_MAX_BYTES: int = 8 * 1024 * 1024     # 8 MB


def get_hero_path() -> Optional[Path]:
    """Return the active hero image, or None if not yet uploaded."""
    if not BRANDING_DIR.exists():
        return None
    for ext in ALLOWED_HERO_EXTS:
        candidate = BRANDING_DIR / f"hero{ext}"
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def save_hero(payload: bytes, extension: str) -> Path:
    """Persist a hero upload to branding/hero.<ext>. Atomic write; replaces prior file."""
    ext = extension.lower().lstrip(".")
    if "." + ext not in ALLOWED_HERO_EXTS:
        raise ValueError(
            f"Hero extension {ext!r} not allowed. "
            f"Use one of: {', '.join(e.lstrip('.') for e in ALLOWED_HERO_EXTS)}."
        )
    if not payload:
        raise ValueError("Hero payload is empty.")
    if len(payload) > HERO_MAX_BYTES:
        raise ValueError(
            f"Hero too large ({len(payload)} bytes). "
            f"Max is {HERO_MAX_BYTES} bytes."
        )
    BRANDING_DIR.mkdir(parents=True, exist_ok=True)
    for prev in BRANDING_DIR.glob("hero.*"):
        try:
            prev.unlink()
        except OSError:
            pass
    target = BRANDING_DIR / f"hero.{ext}"
    tmp    = target.with_suffix(target.suffix + ".tmp")
    tmp.write_bytes(payload)
    os.replace(tmp, target)
    return target


def clear_hero() -> bool:
    """Remove the current hero image if one exists. True iff a file was deleted."""
    p = get_hero_path()
    if p is None:
        return False
    try:
        p.unlink()
        return True
    except OSError:
        return False


# --- Path resolution --------------------------------------------------------

def get_db_path() -> Path:
    """
    Return the absolute path to the currently active workbook.

    Resolution order:
        1. Filename written in active_year.txt, if it exists AND the
           target file actually exists on disk.
        2. attendance_system.xlsx (legacy default).

    Resolved on every call so a year switch is reflected by the next
    request with no restart.
    """
    active = _read_active_year_file()
    if active:
        candidate = BASE_DIR / active
        if candidate.exists():
            return candidate
    return _LEGACY_DB


def get_active_year_filename() -> str:
    """Return the filename of the active workbook (without directory)."""
    return get_db_path().name


def get_lock() -> threading.Lock:
    """Return the shared lock so callers can guard their own writes."""
    return _db_lock


# --- Multi-year management --------------------------------------------------

def list_available_years() -> list[dict]:
    """
    Return one dict per available academic-year workbook found in
    BASE_DIR, sorted with the most recent year first. Each dict:

        {
          "filename": "attendance_2025_2026.xlsx",
          "year_name": "2025-2026",
          "is_legacy": False,
          "is_active": True,
        }

    The legacy attendance_system.xlsx, if present, is included with
    ``is_legacy=True`` and ``year_name=None``.
    """
    active = get_active_year_filename()
    out: list[dict] = []

    for path in sorted(BASE_DIR.glob("attendance_*.xlsx")):
        m = _YEAR_FILENAME_RE.match(path.name)
        if not m:
            continue
        start, end = int(m.group(1)), int(m.group(2))
        if end != start + 1:
            continue  # not a recognised year file
        out.append({
            "filename":  path.name,
            "year_name": f"{start}-{end}",
            "is_legacy": False,
            "is_active": (path.name == active),
            "start":     start,
        })

    out.sort(key=lambda r: -r["start"])  # newest first

    if _LEGACY_DB.exists():
        out.append({
            "filename":  _LEGACY_FILENAME,
            "year_name": None,
            "is_legacy": True,
            "is_active": (_LEGACY_FILENAME == active),
        })

    return out


def set_active_year(filename: str) -> Path:
    """
    Point active_year.txt at `filename`. The file must exist on disk
    and pass the year-filename regex (or equal the legacy filename).
    """
    name = (filename or "").strip()
    if name != _LEGACY_FILENAME and not _YEAR_FILENAME_RE.match(name):
        raise YearError(f"Unknown year file: {name!r}")
    target = BASE_DIR / name
    if not target.exists():
        raise YearError(f"Year file does not exist: {name}")

    tmp = _ACTIVE_YEAR_FILE.with_suffix(".tmp")
    tmp.write_text(name + "\n", encoding="utf-8")
    os.replace(tmp, _ACTIVE_YEAR_FILE)
    return target


def create_year_workbook(year_name: str,
                         *, carry_forward_filter=None) -> dict:
    """
    Create a fresh year-scoped workbook and switch the app to it.

    `year_name` must be 'YYYY-YYYY' with end = start + 1.

    `carry_forward_filter` is an optional callable(student_dict) → bool.
    When omitted, the default is "carry only EnrolledNextYear=Yes".

    Returns a dict summary:
        {
          "filename": str,
          "year_name": str,
          "carried_forward": int,
          "active": True,
        }

    Raises YearError if the input is malformed or the target file
    already exists (we never overwrite a year file in place).
    """
    name = _validate_year_name(year_name)
    new_filename = _year_name_to_filename(name)
    new_path = BASE_DIR / new_filename
    if new_path.exists():
        raise YearError(
            f"Academic year {name} already has a file ({new_filename}); "
            f"refusing to overwrite."
        )

    # Read enrolled students from the CURRENT active workbook.
    current_path = get_db_path()
    enrolled: list[dict] = []
    if current_path.exists():
        with _db_lock:
            wb = load_workbook(current_path, read_only=True)
            try:
                ws = wb[STUDENTS_SHEET] if STUDENTS_SHEET in wb.sheetnames else None
                if ws is not None:
                    headers = [c.value for c in ws[1]]
                    headers = [h for h in headers if h]
                    for raw in ws.iter_rows(min_row=2, values_only=True):
                        if not raw or raw[0] is None:
                            continue
                        rec = {}
                        for i, h in enumerate(headers):
                            if i < len(raw):
                                rec[h] = raw[i]
                        if (carry_forward_filter or _default_carry_filter)(rec):
                            enrolled.append(rec)
            finally:
                wb.close()

    # Build the new workbook.
    wb = Workbook()
    try:
        ws_students = wb.active
        ws_students.title = STUDENTS_SHEET
        _write_headers(ws_students, STUDENTS_HEADERS)

        for student in enrolled:
            row = []
            for h in STUDENTS_HEADERS:
                v = student.get(h, "")
                if v is None:
                    v = ""
                row.append(v)
            # Reset the flag in the new year: we don't know yet whether
            # they'll re-enrol for the year AFTER this one.
            flag_idx = list(STUDENTS_HEADERS).index("EnrolledNextYear")
            row[flag_idx] = "No"
            ws_students.append(row)

        ws_attendance = wb.create_sheet(title=ATTENDANCE_SHEET)
        _write_headers(ws_attendance, ATTENDANCE_HEADERS)

        ws_settings = wb.create_sheet(title=SETTINGS_SHEET)
        _write_headers(ws_settings, SETTINGS_HEADERS)
        ws_settings.append(["AcademicYear",        name])
        ws_settings.append(["CreatedAt",
                            _dt.datetime.now().replace(microsecond=0).isoformat()])
        ws_settings.append(["CarriedForwardCount", len(enrolled)])
        ws_settings.append(["CarriedFromFile",     current_path.name])

        # Absence cases + event log — empty in a fresh year.
        ws_abs = wb.create_sheet(title=ABSENCES_SHEET)
        _write_headers(ws_abs, ABSENCES_HEADERS)
        ws_evt = wb.create_sheet(title=ABSENCE_EVENTS_SHEET)
        _write_headers(ws_evt, ABSENCE_EVENTS_HEADERS)

        # Atomic write to the NEW file (not via save_workbook_atomic,
        # which targets the active path).
        tmp = new_path.with_suffix(new_path.suffix + ".tmp")
        wb.save(tmp)
        os.replace(tmp, new_path)
    finally:
        wb.close()

    # Switch over.
    set_active_year(new_filename)
    return {
        "filename":         new_filename,
        "year_name":        name,
        "carried_forward":  len(enrolled),
        "active":           True,
    }


def get_settings(path: Optional[Path] = None) -> dict:
    """
    Return the Settings sheet (if any) of the given workbook (default
    = active) as a {Key: Value} dict.
    """
    target = path or get_db_path()
    if not target.exists():
        return {}
    out: dict = {}
    with _db_lock:
        wb = load_workbook(target, read_only=True)
        try:
            if SETTINGS_SHEET not in wb.sheetnames:
                return {}
            for row in wb[SETTINGS_SHEET].iter_rows(min_row=2, values_only=True):
                if row and row[0]:
                    out[str(row[0])] = row[1]
        finally:
            wb.close()
    return out


def set_setting(key: str, value: str, path: Optional[Path] = None) -> None:
    """
    Upsert a single Settings row in the active workbook (or the path
    given). Whitelists the keys we allow operators to set so a typo
    can't silently populate junk fields the rest of the app ignores.
    Writes are atomic via save_workbook_atomic.
    """
    ALLOWED = {"SchoolName", "AcademicYear", "PrincipalName",
               "SchoolPhone", "SchoolAddress",
               # v3.5 — calendar config.
               "WorkingDays"}
    key = (key or "").strip()
    if key not in ALLOWED:
        raise ValueError(
            f"Setting {key!r} not editable. Allowed: {', '.join(sorted(ALLOWED))}."
        )
    value = "" if value is None else str(value).strip()
    target = path or get_db_path()
    with _db_lock:
        wb = load_workbook(target)
        try:
            if SETTINGS_SHEET not in wb.sheetnames:
                ws = wb.create_sheet(SETTINGS_SHEET)
                _write_headers(ws, SETTINGS_HEADERS)
            else:
                ws = wb[SETTINGS_SHEET]
                # Self-heal a header-less sheet on the write path too.
                # Belt and braces with _ensure_sheets_exist — if a fresh
                # workbook is dropped in beside a running server, the
                # first write still produces a valid sheet rather than
                # silently appending data into row 1.
                if _headers_missing(ws, SETTINGS_HEADERS):
                    _migrate_settings_sheet(ws)
            # Find existing row.
            updated = False
            for row in ws.iter_rows(min_row=2):
                if row and row[0].value == key:
                    row[1].value = value
                    updated = True
                    break
            if not updated:
                ws.append([key, value])
            save_workbook_atomic(wb)
        finally:
            wb.close()


# --- Internal helpers -------------------------------------------------------

def _default_carry_filter(student: dict) -> bool:
    """The default carry-forward rule: EnrolledNextYear truthy."""
    v = student.get("EnrolledNextYear")
    if v is True:
        return True
    if v is False or v is None:
        return False
    return str(v).strip().lower() in ("yes", "y", "true", "t", "1", "on")


def _read_active_year_file() -> str:
    if not _ACTIVE_YEAR_FILE.exists():
        return ""
    try:
        return _ACTIVE_YEAR_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _validate_year_name(raw: str) -> str:
    """'YYYY-YYYY' → canonical 'YYYY-YYYY'. Raises YearError on bad input."""
    m = _YEAR_NAME_RE.match((raw or "").strip())
    if not m:
        raise YearError(
            "Academic year must be in the form 'YYYY-YYYY' (e.g. 2025-2026)."
        )
    start = int(m.group(1))
    end   = int(m.group(2))
    if end != start + 1:
        raise YearError("End year must be exactly start year + 1.")
    if not (1900 <= start <= 2200):
        raise YearError("Academic year is out of range.")
    return f"{start}-{end}"


def _year_name_to_filename(year_name: str) -> str:
    return f"attendance_{year_name.replace('-', '_')}.xlsx"


# --- Public API: schema init -----------------------------------------------

def save_workbook_atomic(wb) -> None:
    """
    Save the given openpyxl workbook to the ACTIVE db path atomically.

    Writes to a sibling .tmp file first, then os.replace()s it into
    place so a crash mid-save never leaves a half-written .xlsx on
    disk. The caller is responsible for holding `get_lock()` if other
    threads might also be writing.
    """
    _save_atomically(wb)


def init_db() -> Path:
    """
    Ensure the active workbook exists and has the required sheets.

    Safe to call repeatedly (idempotent). Returns the active path.
    """
    target = get_db_path()
    with _db_lock:
        if not target.exists():
            _create_new_workbook(target)
        else:
            _ensure_sheets_exist(target)
    return target


# --- Internal: schema bootstrap --------------------------------------------

def _create_new_workbook(path: Path) -> None:
    """Create a fresh workbook with all required sheets and headers."""
    wb = Workbook()

    default_ws = wb.active
    default_ws.title = STUDENTS_SHEET
    _write_headers(default_ws, STUDENTS_HEADERS)

    ws_att = wb.create_sheet(title=ATTENDANCE_SHEET)
    _write_headers(ws_att, ATTENDANCE_HEADERS)

    ws_set = wb.create_sheet(title=SETTINGS_SHEET)
    _write_headers(ws_set, SETTINGS_HEADERS)
    ws_set.append(["AcademicYear", ""])
    ws_set.append(["CreatedAt",
                   _dt.datetime.now().replace(microsecond=0).isoformat()])

    _atomic_save(wb, path)


def _ensure_sheets_exist(path: Path) -> None:
    """Open the workbook, migrate to current schema, save once if changed.

    Memory: the workbook is loaded with the default eager backend (we
    need to write into it). The try/finally guarantees the underlying
    zip handle is closed even if any of the per-sheet migration helpers
    raises. Without this, init_db() failures on Windows leave a phantom
    `.xlsx` lock that prevents the next process from opening the file.
    """
    wb = load_workbook(path)
    try:
        _ensure_sheets_exist_impl(wb, path)
    finally:
        wb.close()


def _ensure_sheets_exist_impl(wb, path: Path) -> None:
    changed = False

    if STUDENTS_SHEET not in wb.sheetnames:
        ws = wb.create_sheet(title=STUDENTS_SHEET)
        _write_headers(ws, STUDENTS_HEADERS)
        changed = True
    else:
        if _migrate_students_sheet(wb[STUDENTS_SHEET]):
            changed = True

    if ATTENDANCE_SHEET not in wb.sheetnames:
        ws = wb.create_sheet(title=ATTENDANCE_SHEET)
        _write_headers(ws, ATTENDANCE_HEADERS)
        changed = True
    else:
        ws = wb[ATTENDANCE_SHEET]
        if _headers_missing(ws, ATTENDANCE_HEADERS):
            _write_headers(ws, ATTENDANCE_HEADERS)
            changed = True

    if SETTINGS_SHEET not in wb.sheetnames:
        ws = wb.create_sheet(title=SETTINGS_SHEET)
        _write_headers(ws, SETTINGS_HEADERS)
        changed = True
    else:
        # v3.5.1 — Self-heal Settings sheet when headers are missing or
        # corrupted. Older workbooks (or sheets cleared by hand) can land
        # in a state where row 1 is data, not the "Key/Value" header. In
        # that state set_setting() would still APPEND happily, but
        # get_settings() — which iterates `min_row=2` — silently skips
        # the only row and returns {} forever. That makes every PATCH
        # /calendar/working-days look successful while the next GET
        # reverts to defaults. Migrating once on startup repairs the
        # sheet without losing existing values.
        ws = wb[SETTINGS_SHEET]
        if _migrate_settings_sheet(ws):
            changed = True

    # Phase 12 (v2.3) — absences + their immutable event log.
    if ABSENCES_SHEET not in wb.sheetnames:
        ws = wb.create_sheet(title=ABSENCES_SHEET)
        _write_headers(ws, ABSENCES_HEADERS)
        changed = True
    else:
        ws = wb[ABSENCES_SHEET]
        if _headers_missing(ws, ABSENCES_HEADERS):
            _write_headers(ws, ABSENCES_HEADERS)
            changed = True

    if ABSENCE_EVENTS_SHEET not in wb.sheetnames:
        ws = wb.create_sheet(title=ABSENCE_EVENTS_SHEET)
        _write_headers(ws, ABSENCE_EVENTS_HEADERS)
        changed = True
    else:
        ws = wb[ABSENCE_EVENTS_SHEET]
        if _headers_missing(ws, ABSENCE_EVENTS_HEADERS):
            _write_headers(ws, ABSENCE_EVENTS_HEADERS)
            changed = True

    # v3.5 — Calendar sheet (holidays + working-day overrides).
    if CALENDAR_SHEET not in wb.sheetnames:
        ws = wb.create_sheet(title=CALENDAR_SHEET)
        _write_headers(ws, CALENDAR_HEADERS)
        changed = True
    else:
        ws = wb[CALENDAR_SHEET]
        if _headers_missing(ws, CALENDAR_HEADERS):
            _write_headers(ws, CALENDAR_HEADERS)
            changed = True

    if changed:
        _atomic_save(wb, path)


def _migrate_students_sheet(ws) -> bool:
    """Bring the Students worksheet up to current STUDENTS_HEADERS."""
    expected = list(STUDENTS_HEADERS)
    actual = [c.value for c in ws[1]]
    while actual and actual[-1] in (None, ""):
        actual.pop()

    if actual == expected:
        return False

    rows: list[dict] = []
    actual_headers = [str(h) if h is not None else "" for h in actual]
    for raw_row in ws.iter_rows(min_row=2, values_only=True):
        if not raw_row or raw_row[0] is None:
            continue
        record: dict = {}
        for idx, header in enumerate(actual_headers):
            if not header:
                continue
            value = raw_row[idx] if idx < len(raw_row) else None
            record[header] = value
        rows.append(record)

    migrated: list[list] = []
    for record in rows:
        new_row = []
        for header in expected:
            value = record.get(header, "")
            if value is None:
                value = ""
            new_row.append(value)

        legacy_addr = record.get(LEGACY_PARENT_ADDRESS_HEADER)
        if legacy_addr:
            line1_idx = expected.index("AddressLine1")
            curr = new_row[line1_idx]
            if not curr or (isinstance(curr, str) and not curr.strip()):
                new_row[line1_idx] = str(legacy_addr).strip()[:200]

        migrated.append(new_row)

    if ws.max_row >= 1:
        ws.delete_rows(1, ws.max_row)
    ws.append(expected)
    for row in migrated:
        ws.append(row)
    return True


_KNOWN_SETTING_KEYS: frozenset[str] = frozenset({
    "SchoolName", "AcademicYear", "PrincipalName",
    "SchoolPhone", "SchoolAddress",
    # v3.5 — calendar config.
    "WorkingDays",
    # Audit-only keys used by year creation.
    "CreatedAt",
})


def _migrate_settings_sheet(ws) -> bool:
    """
    Ensure the Settings sheet starts with the canonical
    ``Key, Value`` header row, preserving any existing data rows.

    Returns ``True`` if the workbook needs to be saved.
    """
    expected = list(SETTINGS_HEADERS)
    actual = [c.value for c in ws[1]]
    while actual and actual[-1] in (None, ""):
        actual.pop()
    if actual == expected:
        return False

    # Salvage every row whose key looks like a real settings key.
    # We dedupe by key (first occurrence wins) so a misformatted sheet
    # with duplicate "WorkingDays" rows collapses to a single canonical
    # entry instead of compounding the corruption.
    salvaged: list[tuple[str, object]] = []
    seen: set[str] = set()
    for raw in ws.iter_rows(min_row=1, values_only=True):
        if not raw or raw[0] in (None, ""):
            continue
        key = str(raw[0]).strip()
        if key in _KNOWN_SETTING_KEYS and key not in seen:
            value = raw[1] if len(raw) > 1 else None
            salvaged.append((key, value))
            seen.add(key)

    if ws.max_row >= 1:
        ws.delete_rows(1, ws.max_row)
    ws.append(list(expected))
    for key, value in salvaged:
        ws.append([key, value])
    return True


def _write_headers(worksheet, headers: Iterable[str]) -> None:
    for col_index, header in enumerate(headers, start=1):
        worksheet.cell(row=1, column=col_index, value=header)


def _headers_missing(worksheet, expected: Iterable[str]) -> bool:
    expected_list = list(expected)
    actual = [
        worksheet.cell(row=1, column=i + 1).value
        for i in range(len(expected_list))
    ]
    return actual != expected_list


def _save_atomically(wb) -> None:
    """Save to the CURRENT active path atomically."""
    _atomic_save(wb, get_db_path())


def _atomic_save(wb, path: Path) -> None:
    """Save to a specific path atomically (used during year creation)."""
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    wb.save(tmp_path)
    os.replace(tmp_path, path)
