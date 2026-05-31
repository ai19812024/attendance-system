"""
v3.5 — Calendar & Holidays module.

Per-year school calendar layered on top of a configurable
"working days of the week" baseline.

Design
──────
Two independent layers compose to answer "is `d` a school day?":

  1. *Weekly pattern* — admin picks which weekdays count as working
     (e.g. Mon–Fri or Mon–Sat). Stored as a CSV in the Settings sheet
     under `WorkingDays`. Default: Mon–Fri.

  2. *Calendar overrides* — rows in the `Calendar` sheet. Each row has
     a date, a Kind ("holiday" or "working"), an optional Label, and
     audit metadata. A `holiday` row turns a weekly-working day OFF.
     A `working` row turns a weekly-non-working day ON (e.g. a
     Saturday make-up day).

Composition rule (single source of truth — used everywhere):

    is_working_day(d) :=
        (   d ∈ Calendar with Kind = "working")
        OR  (weekday_label(d) ∈ WorkingDays  AND  d ∉ Calendar with Kind = "holiday")

Why this shape
──────────────
* Idempotent — adding a holiday for the same day twice is a no-op.
* Audit-friendly — every override carries CreatedAt + CreatedBy.
* Year-scoped automatically — the Calendar sheet lives inside each
  yearly workbook, so the multi-year switcher gets the right rules.
* Plays with imports — Excel bulk import is just a stream of rows
  appended to the sheet, deduped by Date.

The module is intentionally thin: no I/O caching, no global state
beyond a tiny WorkingDays parse helper. The workbook is the truth.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Iterable, Optional

import openpyxl

import database


# ── Weekly pattern ───────────────────────────────────────────────────────
#
# Order matters — index 0 == Monday, matching `date.weekday()`.

WEEKDAY_LABELS: tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DEFAULT_WORKING_DAYS: tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri")

# Single allow-listed Kind values. Anything else in the sheet is
# ignored at read time and rejected at write time.
KIND_HOLIDAY: str = "holiday"
KIND_WORKING: str = "working"
_ALLOWED_KINDS: frozenset[str] = frozenset({KIND_HOLIDAY, KIND_WORKING})

_MAX_LABEL_LEN: int = 120


class CalendarError(ValueError):
    """Raised when calendar input is invalid (date, kind, label, etc.)."""


# ── Working-days config ──────────────────────────────────────────────────

def _normalise_day(token: str) -> str:
    """Map common spellings to the canonical 3-letter form. Raise on garbage."""
    t = (token or "").strip().lower()
    if not t:
        raise CalendarError("Empty weekday name.")
    aliases = {
        "monday": "Mon", "mon": "Mon",
        "tuesday": "Tue", "tue": "Tue", "tues": "Tue",
        "wednesday": "Wed", "wed": "Wed",
        "thursday": "Thu", "thu": "Thu", "thurs": "Thu",
        "friday": "Fri", "fri": "Fri",
        "saturday": "Sat", "sat": "Sat",
        "sunday": "Sun", "sun": "Sun",
    }
    if t in aliases:
        return aliases[t]
    raise CalendarError(f"Unknown weekday {token!r}. Use Mon/Tue/Wed/Thu/Fri/Sat/Sun.")


def get_working_days() -> tuple[str, ...]:
    """
    Return the configured working weekdays in canonical Mon-first order.
    Falls back to Mon–Fri if the Settings sheet has no value yet — keeps
    fresh installs sane without forcing an admin to configure first.
    """
    raw = (database.get_settings().get("WorkingDays") or "").strip()
    if not raw:
        return DEFAULT_WORKING_DAYS

    seen: set[str] = set()
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        try:
            seen.add(_normalise_day(token))
        except CalendarError:
            # A stray bad token shouldn't break the whole config —
            # just skip it. The setter validates everything strictly.
            continue
    if not seen:
        return DEFAULT_WORKING_DAYS
    return tuple(d for d in WEEKDAY_LABELS if d in seen)


def set_working_days(days: Iterable[str]) -> tuple[str, ...]:
    """
    Validate + persist the weekly working-days pattern.

    Accepts day names in any common spelling/case. Empty list rejected —
    a school with zero working days isn't a school.
    """
    parsed: list[str] = []
    for token in days:
        parsed.append(_normalise_day(token))
    if not parsed:
        raise CalendarError("At least one working day is required.")
    canonical = tuple(d for d in WEEKDAY_LABELS if d in set(parsed))
    database.set_setting("WorkingDays", ",".join(canonical))
    return canonical


# ── Calendar sheet I/O ───────────────────────────────────────────────────

def _validate_date(d) -> str:
    """Coerce input to canonical ISO YYYY-MM-DD or raise."""
    if isinstance(d, date) and not isinstance(d, datetime):
        return d.isoformat()
    if isinstance(d, datetime):
        return d.date().isoformat()
    if isinstance(d, str):
        s = d.strip()
        try:
            return date.fromisoformat(s).isoformat()
        except ValueError as exc:
            raise CalendarError(f"Invalid date {d!r} — expected YYYY-MM-DD.") from exc
    raise CalendarError(f"Invalid date {d!r}.")


def _validate_label(label: Optional[str]) -> str:
    s = (label or "").strip()
    if len(s) > _MAX_LABEL_LEN:
        raise CalendarError(f"Label exceeds {_MAX_LABEL_LEN} characters.")
    return s


def _load_calendar_rows() -> list[dict]:
    """Return all Calendar rows as dicts, in workbook order."""
    path: Path = database.get_db_path()
    wb = openpyxl.load_workbook(path, read_only=True)
    try:
        if database.CALENDAR_SHEET not in wb.sheetnames:
            return []
        ws = wb[database.CALENDAR_SHEET]
        rows: list[dict] = []
        headers = list(database.CALENDAR_HEADERS)
        for raw in ws.iter_rows(min_row=2, values_only=True):
            if not raw or raw[0] in (None, ""):
                continue
            record = {h: (raw[i] if i < len(raw) else None) for i, h in enumerate(headers)}
            kind = str(record.get("Kind") or "").strip().lower()
            if kind not in _ALLOWED_KINDS:
                continue
            # Normalise date — openpyxl can hand us a datetime even
            # though we wrote a string. Defensive coercion keeps
            # downstream consumers oblivious to storage quirks.
            iso = record.get("Date")
            if isinstance(iso, datetime):
                iso = iso.date().isoformat()
            elif isinstance(iso, date):
                iso = iso.isoformat()
            else:
                iso = str(iso or "").strip()
                # Tolerate "YYYY-MM-DD 00:00:00" etc.
                iso = iso.split(" ", 1)[0]
            record["Date"]  = iso
            record["Kind"]  = kind
            record["Label"] = str(record.get("Label") or "").strip()
            record["CreatedAt"] = str(record.get("CreatedAt") or "").strip()
            record["CreatedBy"] = str(record.get("CreatedBy") or "").strip()
            rows.append(record)
        return rows
    finally:
        wb.close()


def list_entries(
    start: Optional[str] = None,
    end: Optional[str] = None,
    kind: Optional[str] = None,
) -> list[dict]:
    """
    Public read API.

    Optional filters:
        start / end — inclusive ISO dates ("YYYY-MM-DD"). Strings
                      compare correctly because the format is lex-sortable.
        kind        — restrict to "holiday" or "working".
    """
    rows = _load_calendar_rows()
    if kind is not None:
        if kind not in _ALLOWED_KINDS:
            raise CalendarError(f"Unknown kind {kind!r}.")
        rows = [r for r in rows if r["Kind"] == kind]
    if start:
        s = _validate_date(start)
        rows = [r for r in rows if r["Date"] >= s]
    if end:
        e = _validate_date(end)
        rows = [r for r in rows if r["Date"] <= e]
    # Stable order = chronological so the UI doesn't need to re-sort.
    rows.sort(key=lambda r: r["Date"])
    return rows


def _upsert_entry(iso_date: str, kind: str, label: str, created_by: str) -> dict:
    """
    Add a row OR update the existing row with the same date.

    A given date can only have one Kind at a time. Re-using the same
    date with a new Kind overwrites the previous entry — i.e. "this
    day is a holiday → actually no, it IS a working day after all"
    is a single in-place flip, not two rows.
    """
    path: Path = database.get_db_path()
    wb = openpyxl.load_workbook(path)
    try:
        ws = wb[database.CALENDAR_SHEET]
        timestamp = datetime.now().isoformat(timespec="seconds")

        # Find an existing row for this date.
        target_row: Optional[int] = None
        for row_idx, row in enumerate(
            ws.iter_rows(min_row=2, values_only=False), start=2,
        ):
            cell_val = row[0].value
            if isinstance(cell_val, datetime):
                cell_val = cell_val.date().isoformat()
            elif isinstance(cell_val, date):
                cell_val = cell_val.isoformat()
            else:
                cell_val = str(cell_val or "").strip().split(" ", 1)[0]
            if cell_val == iso_date:
                target_row = row_idx
                break

        if target_row is None:
            ws.append([iso_date, kind, label, timestamp, created_by])
        else:
            ws.cell(row=target_row, column=1).value = iso_date
            ws.cell(row=target_row, column=2).value = kind
            ws.cell(row=target_row, column=3).value = label
            ws.cell(row=target_row, column=4).value = timestamp
            ws.cell(row=target_row, column=5).value = created_by

        database.save_workbook_atomic(wb)
    finally:
        wb.close()

    return {
        "date": iso_date, "kind": kind, "label": label,
        "createdAt": timestamp, "createdBy": created_by,
    }


def add_holiday(d, label: str = "", created_by: str = "system") -> dict:
    """Mark a date as a holiday (overrides the weekly working-day rule)."""
    return _upsert_entry(_validate_date(d), KIND_HOLIDAY, _validate_label(label), created_by)


def mark_working(d, label: str = "", created_by: str = "system") -> dict:
    """
    Mark a date as a working day even if its weekday is in the
    non-working set (e.g. a Saturday make-up day).
    """
    return _upsert_entry(_validate_date(d), KIND_WORKING, _validate_label(label), created_by)


def remove_entry(d) -> bool:
    """
    Delete the calendar entry for the given date if one exists.

    Returns True iff a row was removed. Idempotent — calling on a
    date with no entry is a no-op (False).
    """
    iso_date = _validate_date(d)
    path: Path = database.get_db_path()
    wb = openpyxl.load_workbook(path)
    try:
        ws = wb[database.CALENDAR_SHEET]
        target_row: Optional[int] = None
        for row_idx, row in enumerate(
            ws.iter_rows(min_row=2, values_only=False), start=2,
        ):
            cell_val = row[0].value
            if isinstance(cell_val, datetime):
                cell_val = cell_val.date().isoformat()
            elif isinstance(cell_val, date):
                cell_val = cell_val.isoformat()
            else:
                cell_val = str(cell_val or "").strip().split(" ", 1)[0]
            if cell_val == iso_date:
                target_row = row_idx
                break
        if target_row is None:
            return False
        ws.delete_rows(target_row, 1)
        database.save_workbook_atomic(wb)
        return True
    finally:
        wb.close()


# ── Working-day evaluation ───────────────────────────────────────────────

def _weekday_label(d: date) -> str:
    return WEEKDAY_LABELS[d.weekday()]


def is_working_day(d) -> bool:
    """
    Resolve whether the given date is a school working day.

    A single round-trip to the workbook is fine here — callers that
    need to evaluate many dates should use `working_day_map` for an
    O(rows) read followed by O(1) lookups per date.
    """
    iso = _validate_date(d)
    target = date.fromisoformat(iso)
    rows = _load_calendar_rows()
    for r in rows:
        if r["Date"] == iso:
            return r["Kind"] == KIND_WORKING
    return _weekday_label(target) in set(get_working_days())


def working_day_map(start, end) -> dict[str, bool]:
    """
    Bulk evaluation for a date range, returning {iso_date: bool}.

    Used by the calendar UI's month view and by reports that need to
    filter many dates at once.
    """
    s = _validate_date(start)
    e = _validate_date(end)
    if s > e:
        raise CalendarError("Range start is after end.")

    overrides = {r["Date"]: r["Kind"] for r in list_entries(start=s, end=e)}
    weekly = set(get_working_days())

    result: dict[str, bool] = {}
    cur = date.fromisoformat(s)
    last = date.fromisoformat(e)
    while cur <= last:
        iso = cur.isoformat()
        kind = overrides.get(iso)
        if kind == KIND_WORKING:
            result[iso] = True
        elif kind == KIND_HOLIDAY:
            result[iso] = False
        else:
            result[iso] = _weekday_label(cur) in weekly
        cur = cur.fromordinal(cur.toordinal() + 1)
    return result


def working_days_count(start, end) -> int:
    """Count the school days in a range — inclusive on both ends."""
    return sum(1 for v in working_day_map(start, end).values() if v)


def today_status() -> dict:
    """
    Compact summary for the dashboard widget.

    Shape:
        {
            "date":      "2026-05-25",
            "weekday":   "Mon",
            "working":   true,
            "reason":    "Weekly working day"  |  "Holiday: Diwali"  | "Override: Make-up day",
            "label":     "" | "<calendar label>",
        }
    """
    today = date.today()
    iso = today.isoformat()
    rows = _load_calendar_rows()
    for r in rows:
        if r["Date"] == iso:
            kind = r["Kind"]
            return {
                "date": iso,
                "weekday": _weekday_label(today),
                "working": kind == KIND_WORKING,
                "reason": (
                    f"Override: {r['Label']}" if kind == KIND_WORKING and r["Label"]
                    else "Override day"      if kind == KIND_WORKING
                    else f"Holiday: {r['Label']}" if r["Label"]
                    else "Holiday"
                ),
                "label": r["Label"],
            }
    weekly_ok = _weekday_label(today) in set(get_working_days())
    return {
        "date": iso,
        "weekday": _weekday_label(today),
        "working": weekly_ok,
        "reason": "Weekly working day" if weekly_ok else "Weekend (non-working weekday)",
        "label": "",
    }


# ── Bulk import ──────────────────────────────────────────────────────────

def import_entries(rows: Iterable[dict], created_by: str = "import") -> dict:
    """
    Append/overwrite a batch of calendar entries from parsed rows.

    Each input row must contain:
        date  — YYYY-MM-DD
        kind  — "holiday" or "working"
        label — optional

    Returns: {"imported": int, "skipped": int, "errors": [str, ...]}
    """
    imported = 0
    skipped = 0
    errors: list[str] = []
    for idx, row in enumerate(rows, start=2):  # 2 = first data row in xlsx
        try:
            iso = _validate_date(row.get("date") or row.get("Date"))
            kind = str(row.get("kind") or row.get("Kind") or "").strip().lower()
            if kind not in _ALLOWED_KINDS:
                raise CalendarError(f"Unknown kind {kind!r}.")
            label = _validate_label(row.get("label") or row.get("Label") or "")
            _upsert_entry(iso, kind, label, created_by)
            imported += 1
        except CalendarError as exc:
            errors.append(f"Row {idx}: {exc}")
            skipped += 1
        except Exception as exc:  # defensive — never crash a bulk job
            errors.append(f"Row {idx}: {exc}")
            skipped += 1
    return {"imported": imported, "skipped": skipped, "errors": errors}
