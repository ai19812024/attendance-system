"""
students.py
-----------
Student-management logic for the Smart Attendance System.

Responsibilities:
    * Validate incoming form data (regex whitelist, length-bounded).
    * List students from the Students sheet of the Excel database.
    * Add a student row, with a TOCTOU-safe duplicate check that runs
      under the same lock as the append.
    * Generate a printable QR code PNG for the StudentID and store it
      under static/qrcodes/<StudentID>.png.

Security notes:
    * StudentID is restricted to [A-Za-z0-9_-]{1,32}, so it is always
      safe to use as a filename component (no path traversal possible).
    * All other fields are length-bounded and trimmed before storage.
    * The duplicate check + append both happen while holding
      database.get_lock(), so two concurrent requests cannot both
      win the race and create duplicate rows.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from typing import Optional

import qrcode
from openpyxl import load_workbook

import database


# --- Storage ----------------------------------------------------------------

QR_DIR: Path = database.BASE_DIR / "static" / "qrcodes"
QR_DIR.mkdir(parents=True, exist_ok=True)


# --- Validation -------------------------------------------------------------

# Strict whitelist for StudentID — also used as a filename component.
_STUDENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")

# Names allow letters (incl. unicode), spaces, dots, hyphens, apostrophes.
_NAME_RE = re.compile(r"^[\w .\-']{1,64}$", re.UNICODE)

# Class identifier — letters, digits, common separators.
_CLASS_RE = re.compile(r"^[\w .\-/]{1,32}$", re.UNICODE)

# Phone — digits, spaces, +, -, parentheses. 6–20 chars.
_PHONE_RE = re.compile(r"^[+\d \-()]{6,20}$")


class ValidationError(ValueError):
    """Raised when a student field fails validation."""


def validate_student(form: dict) -> dict:
    """
    Trim and validate a dict of form fields. Returns a cleaned dict on
    success, or raises ValidationError with a user-friendly message.

    DateOfBirth is optional. If supplied it must be ISO YYYY-MM-DD and
    must not be in the future.
    """
    cleaned = {key: (form.get(key) or "").strip() for key in (
        "StudentID", "Name", "Class", "ParentName", "Phone", "DateOfBirth"
    )}

    if not _STUDENT_ID_RE.match(cleaned["StudentID"]):
        raise ValidationError(
            "StudentID must be 1–32 characters: letters, digits, '-' or '_'."
        )
    if not _NAME_RE.match(cleaned["Name"]):
        raise ValidationError("Name is required (max 64 characters).")
    if not _CLASS_RE.match(cleaned["Class"]):
        raise ValidationError("Class is required (max 32 characters).")
    if not _NAME_RE.match(cleaned["ParentName"]):
        raise ValidationError("Parent name is required (max 64 characters).")
    if not _PHONE_RE.match(cleaned["Phone"]):
        raise ValidationError("Phone must be 6–20 digits/symbols.")

    # DateOfBirth — optional, ISO format, not in the future.
    cleaned["DateOfBirth"] = _validate_dob(cleaned["DateOfBirth"])

    return cleaned


def _validate_dob(raw: str) -> str:
    """
    Validate an optional DOB. Returns the canonical ISO string or "".
    Accepts inputs like 'YYYY-MM-DD' or empty. Rejects future dates.
    """
    if not raw:
        return ""
    try:
        parsed = date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError(
            "DateOfBirth must be in YYYY-MM-DD format."
        ) from exc
    if parsed > date.today():
        raise ValidationError("DateOfBirth cannot be in the future.")
    if parsed.year < 1900:
        raise ValidationError("DateOfBirth year must be 1900 or later.")
    return parsed.isoformat()


def normalize_dob_cell(value) -> str:
    """
    Normalize whatever openpyxl returns for the DOB cell into ISO string.
    Excel may give us a date / datetime / string / None.
    """
    if value is None or value == "":
        return ""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(str(value).strip()).isoformat()
    except (TypeError, ValueError):
        return ""


# --- Read -------------------------------------------------------------------

def list_students() -> list[dict]:
    """Return all rows from the Students sheet as a list of dicts."""
    db_path = database.get_db_path()
    students: list[dict] = []
    with database.get_lock():
        wb = load_workbook(db_path, read_only=True)
        try:
            ws = wb[database.STUDENTS_SHEET]
            for row in ws.iter_rows(min_row=2, values_only=True):
                # Skip blank rows that openpyxl sometimes yields.
                if not row or row[0] is None or str(row[0]).strip() == "":
                    continue
                students.append(dict(zip(database.STUDENTS_HEADERS, row)))
        finally:
            wb.close()
    return students


def get_student(student_id: str) -> Optional[dict]:
    """Return a single student's row, or None if not found."""
    for student in list_students():
        if str(student.get("StudentID")) == student_id:
            return student
    return None


# --- Write ------------------------------------------------------------------

def add_student(cleaned: dict) -> Path:
    """
    Append a validated student row and generate their QR code.

    The duplicate check and the append both run inside the database lock
    to prevent two concurrent requests from both inserting the same ID.

    Returns the absolute path to the saved QR PNG.
    """
    student_id = cleaned["StudentID"]
    db_path = database.get_db_path()

    with database.get_lock():
        wb = load_workbook(db_path)
        try:
            ws = wb[database.STUDENTS_SHEET]

            # Re-check duplicates while holding the lock (TOCTOU-safe).
            for row in ws.iter_rows(min_row=2, values_only=True):
                if row and row[0] is not None \
                        and str(row[0]).strip() == student_id:
                    raise ValidationError(
                        f"StudentID '{student_id}' already exists."
                    )

            # Generate the QR after the dedup check so we don't leave a
            # stray PNG behind on duplicate-ID submissions.
            qr_path = generate_qr(student_id)

            ws.append([
                cleaned["StudentID"],
                cleaned["Name"],
                cleaned["Class"],
                cleaned["ParentName"],
                cleaned["Phone"],
                qr_path.name,  # store filename only, not absolute path
                cleaned.get("DateOfBirth", ""),
            ])
            database.save_workbook_atomic(wb)
        finally:
            wb.close()

    return qr_path


# --- QR generation ----------------------------------------------------------

def generate_qr(student_id: str) -> Path:
    """
    Render a QR code PNG for the given StudentID and save it to QR_DIR.

    Defensive re-validation of student_id ensures we never write outside
    QR_DIR even if a caller forgets to validate first.
    """
    if not _STUDENT_ID_RE.match(student_id):
        raise ValidationError("Invalid StudentID for QR generation.")

    qr = qrcode.QRCode(
        version=None,  # auto-size for the data
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(student_id)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")

    qr_path = QR_DIR / f"{student_id}.png"
    img.save(qr_path)
    return qr_path


def qr_filename(student_id: str) -> str:
    """Return the canonical QR filename for a given StudentID."""
    return f"{student_id}.png"


# --- Bulk insert (used by imports.py) --------------------------------------

def add_students_bulk(cleaned_rows: list[dict]) -> dict:
    """
    Insert many already-validated student dicts in a single workbook open.

    Caller is responsible for having already passed each row through
    validate_student. This function:
        * acquires the DB lock once,
        * checks duplicates against existing StudentIDs and against
          earlier rows in this same batch (case-sensitive),
        * generates a QR PNG for each accepted row,
        * appends accepted rows in order,
        * atomically saves the workbook,
        * returns a summary dict.

    Memory footprint is O(n) only because we collect summary entries;
    the workbook itself is opened once, not per row.

    Returns:
        {
            "added": [str StudentID, ...],
            "skipped_duplicate": [str, ...],
            "errors": [{"row": int, "StudentID": str, "message": str}, ...],
        }
    """
    summary = {"added": [], "skipped_duplicate": [], "errors": []}
    if not cleaned_rows:
        return summary

    db_path = database.get_db_path()
    with database.get_lock():
        wb = load_workbook(db_path)
        try:
            ws = wb[database.STUDENTS_SHEET]

            existing_ids: set[str] = set()
            for row in ws.iter_rows(min_row=2, values_only=True):
                if row and row[0] is not None:
                    existing_ids.add(str(row[0]).strip())

            seen_in_batch: set[str] = set()
            for idx, cleaned in enumerate(cleaned_rows, start=1):
                sid = cleaned.get("StudentID", "")
                if sid in existing_ids or sid in seen_in_batch:
                    summary["skipped_duplicate"].append(sid)
                    continue

                try:
                    qr_path = generate_qr(sid)
                except ValidationError as exc:
                    summary["errors"].append({
                        "row": idx, "StudentID": sid, "message": str(exc),
                    })
                    continue

                ws.append([
                    cleaned["StudentID"],
                    cleaned["Name"],
                    cleaned["Class"],
                    cleaned["ParentName"],
                    cleaned["Phone"],
                    qr_path.name,
                    cleaned.get("DateOfBirth", ""),
                ])
                seen_in_batch.add(sid)
                summary["added"].append(sid)

            if summary["added"]:
                database.save_workbook_atomic(wb)
        finally:
            wb.close()

    return summary


# --- Birthday helpers -------------------------------------------------------

def list_students_with_dob() -> list[dict]:
    """
    Same as list_students() but each row's DateOfBirth is normalized to
    an ISO string ("" if missing/invalid).
    """
    rows = list_students()
    for row in rows:
        row["DateOfBirth"] = normalize_dob_cell(row.get("DateOfBirth"))
    return rows


def students_with_birthday_in_month(month: int) -> list[dict]:
    """Return students whose DOB month matches `month` (1-12), sorted by day."""
    if not isinstance(month, int) or not (1 <= month <= 12):
        raise ValidationError("Month must be between 1 and 12.")

    matched: list[dict] = []
    for row in list_students_with_dob():
        dob = row.get("DateOfBirth") or ""
        if not dob:
            continue
        try:
            parsed = date.fromisoformat(dob)
        except ValueError:
            continue
        if parsed.month == month:
            row["_dob_day"] = parsed.day  # used for sorting
            matched.append(row)

    matched.sort(key=lambda r: (r["_dob_day"], r.get("Name", "")))
    for row in matched:
        row.pop("_dob_day", None)
    return matched


def students_with_birthday_on(target: date) -> list[dict]:
    """Return students whose DOB falls on the given calendar day (any year)."""
    matched: list[dict] = []
    for row in list_students_with_dob():
        dob = row.get("DateOfBirth") or ""
        if not dob:
            continue
        try:
            parsed = date.fromisoformat(dob)
        except ValueError:
            continue
        if parsed.month == target.month and parsed.day == target.day:
            matched.append(row)
    matched.sort(key=lambda r: r.get("Name", ""))
    return matched
