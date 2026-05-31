"""
attendance.py
-------------
Attendance-marking logic for the Smart Attendance System.

Responsibilities:
    * Validate scanned StudentID input.
    * Look up the student in the Students sheet.
    * Mark the student present in the Attendance sheet, with the
      duplicate-per-day rule enforced atomically.
    * Provide a read-only "today's attendance" view for the scanner UI.

Concurrency / memory notes:
    * All workbook handles are closed via try/finally to keep openpyxl
      from leaving file handles dangling under load.
    * Read paths use openpyxl's read_only=True mode (constant memory,
      streaming row iteration) so this scales to thousands of rows.
    * The duplicate-check + append are wrapped in a single acquisition
      of database.get_lock() — no TOCTOU race even with concurrent
      scans from multiple scanner stations.
    * No module-level mutable state; every call reads the workbook
     fresh.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional

from openpyxl import load_workbook

import database
import students as students_mod


# --- Validation -------------------------------------------------------------

# Reuses the same StudentID whitelist as students.py so a scan that
# contains a path-traversal payload or any unexpected character is
# rejected before ever touching the workbook.
_STUDENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

# Hard cap on raw scan input — protects against pathological scanner
# misbehavior or someone pasting garbage into the input field.
_MAX_RAW_LEN = 64


class ScanError(ValueError):
    """Raised when a scan is invalid or cannot be processed."""


# --- Public API -------------------------------------------------------------

def validate_scan(raw: str) -> str:
    """Trim + validate a raw scan string. Return the cleaned StudentID."""
    if raw is None:
        raise ScanError("Empty scan.")
    cleaned = raw.strip()
    if not cleaned:
        raise ScanError("Empty scan.")
    if len(cleaned) > _MAX_RAW_LEN:
        raise ScanError("Scan too long.")
    if not _STUDENT_ID_RE.match(cleaned):
        raise ScanError("Invalid StudentID format.")
    return cleaned


def mark_attendance(raw_student_id: str) -> dict:
    """
    Mark the given student present for today.

    Returns a dict shaped for the JSON endpoint:
        {
            "status": "present" | "duplicate" | "unknown" | "non_working",
            "student": {StudentID, Name, Class} | None,
            "date": "YYYY-MM-DD",
            "time": "HH:MM:SS" | None,
            "message": str,
        }

    Raises ScanError for malformed input. The status field is the
    *outcome*, not an error — the caller maps it to HTTP codes.
    """
    student_id = validate_scan(raw_student_id)

    today = date.today().isoformat()
    now_time = datetime.now().strftime("%H:%M:%S")

    # v3.5 — refuse scans on non-working days. We check BEFORE looking
    # up the student so we don't leak roster information via timing.
    # Import locally so attendance.py doesn't carry a hard dependency
    # on calendar_mod for installs that skip it.
    try:
        import calendar_mod  # noqa: WPS433 — intentional local import
        if not calendar_mod.is_working_day(today):
            status = calendar_mod.today_status()
            return {
                "status":  "non_working",
                "student": None,
                "date":    today,
                "time":    None,
                "message": (
                    f"Today is not a school working day "
                    f"({status.get('reason') or 'non-working day'}). "
                    "Add a working-day override on the Calendar page "
                    "if you need to record attendance today."
                ),
            }
    except Exception:
        # Calendar layer missing or broken — fall through to legacy
        # behaviour rather than block scanning.
        pass

    with database.get_lock():
        wb = load_workbook(database.get_db_path())
        try:
            students_ws = wb[database.STUDENTS_SHEET]
            attendance_ws = wb[database.ATTENDANCE_SHEET]

            student = _find_student(students_ws, student_id)
            if student is None:
                return {
                    "status": "unknown",
                    "student": None,
                    "date": today,
                    "time": None,
                    "message": f"StudentID '{student_id}' not found.",
                }

            if _already_marked(attendance_ws, student_id, today):
                return {
                    "status": "duplicate",
                    "student": _public_student(student),
                    "date": today,
                    "time": None,
                    "message": (
                        f"{student['Name']} already marked present today."
                    ),
                }

            attendance_ws.append([
                student["StudentID"],
                student["Name"],
                student["Class"],
                today,
                now_time,
                "Present",
            ])
            database.save_workbook_atomic(wb)
        finally:
            wb.close()

    return {
        "status": "present",
        "student": _public_student(student),
        "date": today,
        "time": now_time,
        "message": f"{student['Name']} marked present at {now_time}.",
    }


def _public_student(student: dict) -> dict:
    """
    Return a copy of a student dict shaped for external responses.

    Drops DateOfBirth (per Phase 8: never expose DOB to attendance/UI
    consumers) and adds a derived `Age` integer in its place. DOB
    remains intact in the Excel store for compliance / reporting /
    government-form generation.
    """
    public = dict(student)
    dob = public.pop("DateOfBirth", None)
    public["Age"] = students_mod.calculate_age(dob)
    return public


def list_today_attendance(limit: int = 200) -> list[dict]:
    """
    Return today's attendance rows, newest last. Bounded by `limit` to
    keep memory and payload size predictable on long days.
    """
    if limit <= 0:
        return []

    today = date.today().isoformat()
    db_path = database.get_db_path()
    rows: list[dict] = []

    with database.get_lock():
        wb = load_workbook(db_path, read_only=True)
        try:
            ws = wb[database.ATTENDANCE_SHEET]
            for row in ws.iter_rows(min_row=2, values_only=True):
                if not row or row[0] is None:
                    continue
                if _row_date_str(row[3]) != today:
                    continue
                rows.append(dict(zip(database.ATTENDANCE_HEADERS, row)))
        finally:
            wb.close()

    if len(rows) > limit:
        rows = rows[-limit:]
    return rows


# --- Internal helpers -------------------------------------------------------

def _find_student(students_ws, student_id: str) -> Optional[dict]:
    """Linear scan of the Students sheet. Returns dict or None."""
    for row in students_ws.iter_rows(min_row=2, values_only=True):
        if not row or row[0] is None:
            continue
        if str(row[0]).strip() == student_id:
            return dict(zip(database.STUDENTS_HEADERS, row))
    return None


def _already_marked(attendance_ws, student_id: str, today_iso: str) -> bool:
    """True if a Present row exists for this StudentID + today."""
    for row in attendance_ws.iter_rows(min_row=2, values_only=True):
        if not row or row[0] is None:
            continue
        if str(row[0]).strip() != student_id:
            continue
        if _row_date_str(row[3]) == today_iso:
            return True
    return False


def _row_date_str(cell_value) -> str:
    """
    Normalize an Excel date cell to ISO YYYY-MM-DD.

    openpyxl may return either a date/datetime object (if Excel
    interpreted the cell as a date) or a plain string (if it was
    written as text). Handle both so the dedup check is reliable.
    """
    if cell_value is None:
        return ""
    if isinstance(cell_value, datetime):
        return cell_value.date().isoformat()
    if isinstance(cell_value, date):
        return cell_value.isoformat()
    return str(cell_value).strip()


# --- Backward-compatible alias (per AGENTS.md "Functions Required") --------

def list_attendance_for_students(
    student_ids: list[str],
    *,
    since: Optional[date] = None,
    limit: int = 500,
) -> list[dict]:
    """
    Return attendance rows for the given StudentIDs, newest first.

    Used by the parent portal to render history for a parent's
    children. Year-scoped to the active workbook.
    """
    if not student_ids:
        return []
    wanted = {str(s).strip() for s in student_ids if s}
    cutoff = since.isoformat() if since else None
    rows: list[dict] = []
    with database.get_lock():
        wb = load_workbook(database.get_db_path(), read_only=True)
        try:
            ws = wb[database.ATTENDANCE_SHEET]
            for raw in ws.iter_rows(min_row=2, values_only=True):
                if not raw or raw[0] is None:
                    continue
                if str(raw[0]).strip() not in wanted:
                    continue
                row = dict(zip(database.ATTENDANCE_HEADERS, raw))
                row_date = _row_date_str(row.get("Date"))
                if cutoff and row_date < cutoff:
                    continue
                row["Date"] = row_date
                rows.append(row)
        finally:
            wb.close()
    rows.sort(key=lambda r: (r.get("Date") or "", r.get("Time") or ""),
              reverse=True)
    return rows[:limit]


def check_duplicate(student_id: str, target_date: Optional[date] = None) -> bool:
    """
    Public dedup check used by external scripts. Returns True if the
    given StudentID already has a Present row for `target_date`
    (defaults to today). Matches AGENTS.md's "check_duplicate()" name.
    """
    sid = (student_id or "").strip()
    if not sid:
        return False
    target_iso = (target_date or date.today()).isoformat()
    with database.get_lock():
        wb = load_workbook(database.get_db_path(), read_only=True)
        try:
            ws = wb[database.ATTENDANCE_SHEET]
            return _already_marked(ws, sid, target_iso)
        finally:
            wb.close()
