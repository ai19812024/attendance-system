"""
database.py
-----------
Excel-backed storage for the Smart Attendance System.

Phase 1 responsibilities:
    * Create attendance_system.xlsx if it does not exist.
    * Ensure both required sheets (Students, Attendance) exist with
      the correct headers defined in CLAUDE.md.
    * Provide a safe, thread-aware handle (file lock) for future phases
      that will read/write attendance records.

Design notes:
    * We use openpyxl directly for schema setup (cheap, no pandas needed).
    * A module-level threading.Lock guards all writes so concurrent Flask
      request threads cannot corrupt the workbook.
    * Headers are declared once as constants so future phases can import
      them instead of hard-coding column names.
"""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Iterable

from openpyxl import Workbook, load_workbook

# --- Configuration ----------------------------------------------------------

# Resolve the Excel path relative to this file so the app works no matter
# what the current working directory is when Flask is launched.
BASE_DIR: Path = Path(__file__).resolve().parent
DB_PATH: Path = BASE_DIR / "attendance_system.xlsx"

# Sheet names + headers (kept in sync with CLAUDE.md "Excel Structure").
STUDENTS_SHEET: str = "Students"
ATTENDANCE_SHEET: str = "Attendance"

STUDENTS_HEADERS: tuple[str, ...] = (
    "StudentID",
    "Name",
    "Class",
    "ParentName",
    "Phone",
    "Barcode",
    "DateOfBirth",  # ISO YYYY-MM-DD; optional. Added in Phase 4a.
)

ATTENDANCE_HEADERS: tuple[str, ...] = (
    "StudentID",
    "Name",
    "Class",
    "Date",
    "Time",
    "Status",
)

# A single lock for all workbook writes. Excel files cannot be safely
# written from multiple threads at once.
_db_lock = threading.Lock()


# --- Public API -------------------------------------------------------------

def get_db_path() -> Path:
    """Return the absolute path to the Excel database file."""
    return DB_PATH


def get_lock() -> threading.Lock:
    """Return the shared lock so future phases can guard their writes."""
    return _db_lock


def save_workbook_atomic(wb) -> None:
    """
    Save the given openpyxl workbook to DB_PATH atomically.

    Writes to a sibling .tmp file first, then os.replace()s it into place
    so a crash mid-save never leaves a half-written .xlsx on disk. The
    caller is responsible for holding `get_lock()` if other threads might
    also be writing.
    """
    _save_atomically(wb)


def init_db() -> Path:
    """
    Ensure the Excel database exists and has the required sheets.

    Safe to call repeatedly (idempotent). Returns the path on success.
    """
    with _db_lock:
        if not DB_PATH.exists():
            _create_new_workbook()
        else:
            _ensure_sheets_exist()
    return DB_PATH


# --- Internal helpers -------------------------------------------------------

def _create_new_workbook() -> None:
    """Create a fresh workbook with both required sheets and headers."""
    wb = Workbook()

    # openpyxl creates a default "Sheet" — repurpose it as Students.
    default_ws = wb.active
    default_ws.title = STUDENTS_SHEET
    _write_headers(default_ws, STUDENTS_HEADERS)

    attendance_ws = wb.create_sheet(title=ATTENDANCE_SHEET)
    _write_headers(attendance_ws, ATTENDANCE_HEADERS)

    _save_atomically(wb)


def _ensure_sheets_exist() -> None:
    """Open existing workbook, add any missing sheet/headers, save if changed."""
    wb = load_workbook(DB_PATH)
    changed = False

    if STUDENTS_SHEET not in wb.sheetnames:
        ws = wb.create_sheet(title=STUDENTS_SHEET)
        _write_headers(ws, STUDENTS_HEADERS)
        changed = True
    else:
        ws = wb[STUDENTS_SHEET]
        if _headers_missing(ws, STUDENTS_HEADERS):
            _write_headers(ws, STUDENTS_HEADERS)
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

    if changed:
        _save_atomically(wb)


def _write_headers(worksheet, headers: Iterable[str]) -> None:
    """Write header row at row 1 (overwrites whatever is there)."""
    for col_index, header in enumerate(headers, start=1):
        worksheet.cell(row=1, column=col_index, value=header)


def _headers_missing(worksheet, expected: Iterable[str]) -> bool:
    """Return True if the first row does not match the expected headers."""
    expected_list = list(expected)
    actual = [
        worksheet.cell(row=1, column=i + 1).value
        for i in range(len(expected_list))
    ]
    return actual != expected_list


def _save_atomically(wb) -> None:
    """
    Save workbook via a temp file + os.replace to avoid leaving a half-written
    Excel file on disk if the process is killed mid-save.
    """
    tmp_path = DB_PATH.with_suffix(DB_PATH.suffix + ".tmp")
    wb.save(tmp_path)
    os.replace(tmp_path, DB_PATH)
