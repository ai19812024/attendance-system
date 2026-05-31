"""
absences.py
-----------
CRM-style absence-case ledger for v2.3.

Each absence is a record on the Absences sheet of the active workbook.
Every mutation (create, status change, note) appends an immutable row
to the AbsenceEvents sheet so the drawer can render a full timeline.

Year-scoped by construction: reads + writes go through
`database.get_db_path()`, so switching the active year flips the
case list automatically on the next request.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import date, datetime
from typing import Iterable, Optional

from openpyxl import load_workbook

import database
import students


# --- Constants -------------------------------------------------------------

VALID_STATUSES: frozenset[str] = frozenset((
    "requested", "approved", "denied", "expired",
))
VALID_REASONS: frozenset[str] = frozenset((
    "illness", "family", "sport", "religious", "other",
))

# State machine for status transitions. Maps current → allowed next set.
# `expired` is terminal; admins may move denied → requested to reopen.
_STATUS_TRANSITIONS: dict[str, frozenset[str]] = {
    "requested": frozenset({"approved", "denied", "expired"}),
    "approved":  frozenset({"expired", "denied"}),
    "denied":    frozenset({"requested", "approved"}),
    "expired":   frozenset(),
}

# Hard caps so a hostile payload can't bloat the workbook.
MAX_REASON_TEXT = 500
MAX_NOTE_TEXT   = 1000
MAX_LIST_ROWS   = 1000


class AbsenceError(ValueError):
    """User-facing validation / business-rule failure."""


# --- ID helper -------------------------------------------------------------

_ID_RE = re.compile(r"^abs_[A-Za-z0-9]{12}$")


def _new_id() -> str:
    return "abs_" + secrets.token_hex(6)


def _new_event_id() -> str:
    return "evt_" + secrets.token_hex(6)


# --- Reads -----------------------------------------------------------------

def list_absences(
    *,
    status: Optional[str] = None,
    student_id: Optional[str] = None,
    limit: int = MAX_LIST_ROWS,
) -> list[dict]:
    """
    Return absence records, newest first. Filters are optional and
    composable. Caps at MAX_LIST_ROWS to keep response size bounded.
    """
    if status is not None and status not in VALID_STATUSES:
        raise AbsenceError(f"Invalid status filter: {status!r}.")
    if student_id is not None and not students._STUDENT_ID_RE.match(student_id):
        raise AbsenceError("Invalid StudentID filter.")
    if limit <= 0:
        return []

    out: list[dict] = []
    with database.get_lock():
        wb = load_workbook(database.get_db_path(), read_only=True)
        try:
            if database.ABSENCES_SHEET not in wb.sheetnames:
                return []
            ws = wb[database.ABSENCES_SHEET]
            for raw in ws.iter_rows(min_row=2, values_only=True):
                if not raw or raw[0] is None:
                    continue
                row = dict(zip(database.ABSENCES_HEADERS, raw))
                if status is not None and row.get("Status") != status:
                    continue
                if student_id is not None and row.get("StudentID") != student_id:
                    continue
                out.append(_normalize_row(row))
        finally:
            wb.close()

    # Newest first by CreatedAt.
    out.sort(key=lambda r: r.get("CreatedAt") or "", reverse=True)
    return out[:limit]


def get_absence(absence_id: str) -> Optional[dict]:
    """Return the case + its full timeline, or None if not found."""
    if not absence_id or not _ID_RE.match(absence_id):
        return None
    with database.get_lock():
        wb = load_workbook(database.get_db_path(), read_only=True)
        try:
            ws = wb[database.ABSENCES_SHEET]
            for raw in ws.iter_rows(min_row=2, values_only=True):
                if not raw or raw[0] != absence_id:
                    continue
                row = dict(zip(database.ABSENCES_HEADERS, raw))
                events = _read_events(wb, absence_id)
                normalized = _normalize_row(row)
                normalized["events"] = events
                return normalized
            return None
        finally:
            wb.close()


def _read_events(wb, absence_id: str) -> list[dict]:
    """Read the timeline for one case, oldest first."""
    if database.ABSENCE_EVENTS_SHEET not in wb.sheetnames:
        return []
    ws = wb[database.ABSENCE_EVENTS_SHEET]
    events: list[dict] = []
    for raw in ws.iter_rows(min_row=2, values_only=True):
        if not raw or raw[0] is None or raw[1] != absence_id:
            continue
        events.append(_normalize_event(
            dict(zip(database.ABSENCE_EVENTS_HEADERS, raw))
        ))
    events.sort(key=lambda e: e.get("At") or "")
    return events


# --- Writes ----------------------------------------------------------------

def create_absence(
    *,
    student_id: str,
    start_date: str,
    end_date: str = "",
    reason_code: str,
    reason_text: str = "",
    actor: dict,
    initial_status: str = "requested",
) -> dict:
    """
    Create a new absence case. The caller decides whether the case
    starts as `requested` (teacher submitted) or `approved` (admin
    pre-approved); the API layer enforces that. Returns the full
    case dict including the bootstrap `created` event.
    """
    sid = (student_id or "").strip()
    if not students._STUDENT_ID_RE.match(sid):
        raise AbsenceError("Invalid StudentID.")
    if students.get_student(sid) is None:
        raise AbsenceError(f"StudentID {sid!r} not found.")

    start = _parse_date(start_date, "Start date")
    end = _parse_optional_date(end_date, "End date")
    if end is not None and end < start:
        raise AbsenceError("End date cannot be before start date.")

    reason_code = (reason_code or "").strip().lower()
    if reason_code not in VALID_REASONS:
        raise AbsenceError(
            f"Reason must be one of: {', '.join(sorted(VALID_REASONS))}."
        )

    reason_text = _clean_text(reason_text, MAX_REASON_TEXT)
    if initial_status not in VALID_STATUSES:
        raise AbsenceError(f"Invalid initial status: {initial_status!r}.")

    absence_id = _new_id()
    now = _now_iso()
    row = {
        "AbsenceID":  absence_id,
        "StudentID":  sid,
        "StartDate":  start.isoformat(),
        "EndDate":    end.isoformat() if end else "",
        "Status":     initial_status,
        "ReasonCode": reason_code,
        "ReasonText": reason_text,
        "CreatedAt":  now,
        "CreatedBy":  str(actor.get("id") or ""),
        "DecidedAt":  now if initial_status != "requested" else "",
        "DecidedBy":  str(actor.get("id") or "") if initial_status != "requested" else "",
    }

    with database.get_lock():
        wb = load_workbook(database.get_db_path())
        try:
            ws = wb[database.ABSENCES_SHEET]
            ws.append([row[h] for h in database.ABSENCES_HEADERS])
            _append_event(
                wb, absence_id, actor, "created",
                {"status": initial_status},
            )
            database.save_workbook_atomic(wb)
        finally:
            wb.close()

    return get_absence(absence_id) or _normalize_row(row)


def update_status(
    *,
    absence_id: str,
    new_status: str,
    actor: dict,
    note: str = "",
) -> dict:
    """
    Transition a case. Enforces the allowed-next set per
    _STATUS_TRANSITIONS. Appends a `status_changed` event.
    """
    if not _ID_RE.match(absence_id):
        raise AbsenceError("Invalid AbsenceID.")
    if new_status not in VALID_STATUSES:
        raise AbsenceError(f"Invalid status: {new_status!r}.")

    note = _clean_text(note, MAX_NOTE_TEXT)
    now = _now_iso()

    with database.get_lock():
        wb = load_workbook(database.get_db_path())
        try:
            ws = wb[database.ABSENCES_SHEET]
            header_index = {h: i + 1 for i, h in enumerate(database.ABSENCES_HEADERS)}

            row_idx = None
            current_status = None
            for idx, row in enumerate(ws.iter_rows(min_row=2), start=2):
                if row and row[0].value == absence_id:
                    row_idx = idx
                    current_status = row[header_index["Status"] - 1].value
                    break
            if row_idx is None:
                raise AbsenceError(f"Absence {absence_id!r} not found.")

            allowed = _STATUS_TRANSITIONS.get(str(current_status), frozenset())
            if new_status == current_status:
                raise AbsenceError("Status is already set to that value.")
            if new_status not in allowed:
                raise AbsenceError(
                    f"Cannot transition {current_status} → {new_status}."
                )

            ws.cell(row=row_idx, column=header_index["Status"],
                    value=new_status)
            ws.cell(row=row_idx, column=header_index["DecidedAt"],
                    value=now)
            ws.cell(row=row_idx, column=header_index["DecidedBy"],
                    value=str(actor.get("id") or ""))

            _append_event(
                wb, absence_id, actor, "status_changed",
                {"from": current_status, "to": new_status, "note": note},
            )
            database.save_workbook_atomic(wb)
        finally:
            wb.close()

    return get_absence(absence_id) or {}


def add_note(*, absence_id: str, actor: dict, text: str) -> dict:
    """Append a free-text note to the timeline."""
    if not _ID_RE.match(absence_id):
        raise AbsenceError("Invalid AbsenceID.")
    text = _clean_text(text, MAX_NOTE_TEXT)
    if not text:
        raise AbsenceError("Note text is required.")

    with database.get_lock():
        wb = load_workbook(database.get_db_path())
        try:
            # Existence check.
            ws = wb[database.ABSENCES_SHEET]
            exists = any(
                row and row[0] == absence_id
                for row in ws.iter_rows(min_row=2, values_only=True)
            )
            if not exists:
                raise AbsenceError(f"Absence {absence_id!r} not found.")
            _append_event(wb, absence_id, actor, "note_added", {"text": text})
            database.save_workbook_atomic(wb)
        finally:
            wb.close()

    return get_absence(absence_id) or {}


# --- Internal helpers ------------------------------------------------------

def _append_event(wb, absence_id: str, actor: dict,
                  kind: str, payload: dict) -> None:
    """Write one row into AbsenceEvents (no save — caller saves once)."""
    ws = wb[database.ABSENCE_EVENTS_SHEET]
    ws.append([
        _new_event_id(),
        absence_id,
        _now_iso(),
        str(actor.get("id") or ""),
        str(actor.get("name") or actor.get("email") or ""),
        kind,
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
    ])


def _now_iso() -> str:
    return datetime.now().replace(microsecond=0).isoformat()


def _parse_date(raw, field: str) -> date:
    if isinstance(raw, date) and not isinstance(raw, datetime):
        return raw
    if isinstance(raw, datetime):
        return raw.date()
    try:
        return date.fromisoformat(str(raw).strip())
    except (TypeError, ValueError) as exc:
        raise AbsenceError(f"{field} must be in YYYY-MM-DD format.") from exc


def _parse_optional_date(raw, field: str) -> Optional[date]:
    if raw is None or str(raw).strip() == "":
        return None
    return _parse_date(raw, field)


def _clean_text(raw: str, cap: int) -> str:
    if not raw:
        return ""
    cleaned = "".join(
        ch for ch in str(raw) if ch in "\n\t" or ord(ch) >= 32
    ).strip()
    return cleaned[:cap]


def _normalize_row(row: dict) -> dict:
    """Convert any openpyxl date/datetime cells to ISO strings."""
    out = dict(row)
    for k in ("StartDate", "EndDate"):
        v = out.get(k)
        if isinstance(v, datetime):
            out[k] = v.date().isoformat()
        elif isinstance(v, date):
            out[k] = v.isoformat()
        elif v is None:
            out[k] = ""
    for k in ("CreatedAt", "DecidedAt"):
        v = out.get(k)
        if isinstance(v, datetime):
            out[k] = v.isoformat()
        elif v is None:
            out[k] = ""
    return out


def _normalize_event(ev: dict) -> dict:
    out = dict(ev)
    v = out.get("At")
    if isinstance(v, datetime):
        out["At"] = v.isoformat()
    elif v is None:
        out["At"] = ""
    # Decode payload JSON; if malformed, surface raw.
    raw_payload = out.get("Payload")
    if isinstance(raw_payload, str) and raw_payload.startswith("{"):
        try:
            out["Payload"] = json.loads(raw_payload)
        except json.JSONDecodeError:
            pass
    return out
