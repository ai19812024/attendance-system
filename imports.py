"""
imports.py
----------
Bulk student import from .xlsx and .csv files, plus sample-template
generation for both formats.

Security notes:
    * Hard cap on file size (MAX_FILE_BYTES) to defeat memory-exhaust
      uploads. Caller (the Flask route) re-checks; we re-check inside.
    * Hard cap on row count (MAX_ROWS) — even within size limit, a
      cleverly crafted file could explode in memory once parsed.
    * .xlsx is opened with read_only=True so rows stream and openpyxl
      doesn't load the whole worksheet into RAM.
    * Per-row validation goes through students.validate_student so
      the same regex whitelists apply as the manual form path.
    * Errors are collected per-row and reported to the user; one bad
      row never kills the whole batch.
    * A successful import calls students.add_students_bulk which holds
      the DB lock across all inserts and saves once at the end.
"""

from __future__ import annotations

import csv
import io
from typing import IO

from openpyxl import Workbook, load_workbook

import database
import students


# --- Limits -----------------------------------------------------------------

MAX_FILE_BYTES: int = 5 * 1024 * 1024   # 5 MB
MAX_ROWS:        int = 5_000

# Mapping of header → canonical field name we expect in the upload.
# Any row without these headers is rejected immediately.
EXPECTED_HEADERS: tuple[str, ...] = (
    "StudentID", "Name", "Class", "ParentName", "Phone",
    "DateOfBirth", "ParentEmail",
    # Phase 6 — structured mailing address
    "AddressLine1", "AddressLine2", "ApartmentNumber",
    "City", "State", "ZipCode", "Country",
    # Phase 9 — re-enrollment flag
    "EnrolledNextYear",
)

# Headers that MAY be missing without rejecting the upload. Anything
# not in this set triggers a "Missing required columns" error.
# All address fields are individually optional in the FILE; the
# per-row validator (students.validate_student) still enforces the
# "all required when any required filled" rule.
_OPTIONAL_HEADERS: frozenset[str] = frozenset((
    "DateOfBirth", "ParentEmail",
    "AddressLine1", "AddressLine2", "ApartmentNumber",
    "City", "State", "ZipCode", "Country",
    "EnrolledNextYear",
))


class ImportError_(ValueError):
    """Raised when the upload itself is malformed (vs. a single bad row)."""


# --- Public API -------------------------------------------------------------

def import_from_upload(filename: str, stream: IO[bytes]) -> dict:
    """
    Dispatch on file extension. Returns the same summary dict as
    students.add_students_bulk, plus a `parse_errors` field for
    rows that failed validation before insert.
    """
    if not filename:
        raise ImportError_("Missing filename.")

    lower = filename.lower()
    raw = _read_capped(stream)

    if lower.endswith(".xlsx"):
        cleaned, parse_errors = _parse_xlsx(raw)
    elif lower.endswith(".csv"):
        cleaned, parse_errors = _parse_csv(raw)
    else:
        raise ImportError_(
            "Only .xlsx and .csv files are supported."
        )

    insert_summary = students.add_students_bulk(cleaned)
    insert_summary["parse_errors"] = parse_errors
    return insert_summary


_SAMPLE_ROWS: tuple[tuple[str, ...], ...] = (
    # StudentID, Name, Class, ParentName, Phone, DateOfBirth, ParentEmail,
    # AddressLine1, AddressLine2, ApartmentNumber, City, State, ZipCode,
    # Country, EnrolledNextYear
    ("S1001", "Asha Kumar", "10-A", "Ravi Kumar",
     "+91 9000000001", "2010-04-12", "ravi.kumar@example.com",
     "12 MG Road",        "Indiranagar", "",
     "Bengaluru", "Karnataka", "560038", "India",
     "Yes"),
    ("S1002", "John Smith", "10-B", "Mary Smith",
     "+1 555 0100",   "2010-08-30", "mary.smith@example.com",
     "221B Baker Street", "",            "B",
     "London",    "Greater London", "NW1 6XE", "United Kingdom",
     "No"),
)


def sample_xlsx_bytes() -> bytes:
    """A minimal example workbook with the expected headers + 2 demo rows."""
    wb = Workbook()
    try:
        ws = wb.active
        ws.title = "Students"
        ws.append(list(EXPECTED_HEADERS))
        for row in _SAMPLE_ROWS:
            ws.append(list(row))
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    finally:
        wb.close()


def sample_csv_bytes() -> bytes:
    """CSV variant of the sample, UTF-8 with BOM for Excel friendliness."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(EXPECTED_HEADERS)
    for row in _SAMPLE_ROWS:
        writer.writerow(row)
    return ("﻿" + buf.getvalue()).encode("utf-8")


# --- Internal: streaming readers --------------------------------------------

def _read_capped(stream: IO[bytes]) -> bytes:
    """Read at most MAX_FILE_BYTES + 1 bytes; reject if oversized."""
    data = stream.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ImportError_(
            f"File too large (max {MAX_FILE_BYTES // 1024} KB)."
        )
    if not data:
        raise ImportError_("File is empty.")
    return data


def _parse_xlsx(raw: bytes) -> tuple[list[dict], list[dict]]:
    """Stream xlsx rows. Returns (cleaned_rows, parse_errors)."""
    cleaned: list[dict] = []
    errors: list[dict] = []

    wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
    try:
        ws = wb.active
        rows_iter = ws.iter_rows(values_only=True)
        try:
            header_row = next(rows_iter)
        except StopIteration:
            raise ImportError_("File has no rows.")

        header_map = _index_headers(header_row)

        for line_no, raw_row in enumerate(rows_iter, start=2):
            if line_no - 1 > MAX_ROWS:
                errors.append({
                    "row": line_no,
                    "StudentID": "",
                    "message": f"Row limit reached ({MAX_ROWS}). Remaining rows skipped.",
                })
                break
            if not raw_row or all(cell is None for cell in raw_row):
                continue
            form = _row_to_form(raw_row, header_map)
            cleaned_row, err = _validate_row(form)
            if err:
                errors.append({"row": line_no, "StudentID": form.get("StudentID", ""), "message": err})
            else:
                cleaned.append(cleaned_row)
    finally:
        wb.close()

    return cleaned, errors


def _parse_csv(raw: bytes) -> tuple[list[dict], list[dict]]:
    """Parse a UTF-8 CSV (BOM tolerated). Returns (cleaned_rows, parse_errors)."""
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ImportError_("CSV must be UTF-8 encoded.") from exc

    cleaned: list[dict] = []
    errors: list[dict] = []

    reader = csv.reader(io.StringIO(text))
    try:
        header_row = next(reader)
    except StopIteration:
        raise ImportError_("File has no rows.")

    header_map = _index_headers(header_row)

    for line_no, raw_row in enumerate(reader, start=2):
        if line_no - 1 > MAX_ROWS:
            errors.append({
                "row": line_no,
                "StudentID": "",
                "message": f"Row limit reached ({MAX_ROWS}). Remaining rows skipped.",
            })
            break
        if not raw_row or all((cell or "").strip() == "" for cell in raw_row):
            continue
        form = _row_to_form(raw_row, header_map)
        cleaned_row, err = _validate_row(form)
        if err:
            errors.append({"row": line_no, "StudentID": form.get("StudentID", ""), "message": err})
        else:
            cleaned.append(cleaned_row)

    return cleaned, errors


# --- Helpers ----------------------------------------------------------------

def _index_headers(header_row) -> dict[str, int]:
    """Map expected header names to their column index in this file."""
    norm = [str(c).strip() if c is not None else "" for c in header_row]
    mapping: dict[str, int] = {}
    for col_idx, name in enumerate(norm):
        if name in EXPECTED_HEADERS and name not in mapping:
            mapping[name] = col_idx

    missing = [h for h in EXPECTED_HEADERS
               if h not in mapping and h not in _OPTIONAL_HEADERS]
    if missing:
        raise ImportError_(
            "Missing required columns: " + ", ".join(missing)
        )
    return mapping


def _row_to_form(raw_row, header_map: dict[str, int]) -> dict:
    """Pull values out of a raw row (tuple/list) into a dict by header."""
    form: dict[str, str] = {}
    for header in EXPECTED_HEADERS:
        idx = header_map.get(header)
        if idx is None or idx >= len(raw_row):
            form[header] = ""
            continue
        cell = raw_row[idx]
        if header == "DateOfBirth":
            form[header] = students.normalize_dob_cell(cell)
        else:
            form[header] = "" if cell is None else str(cell).strip()
    return form


def _validate_row(form: dict) -> tuple[dict, str | None]:
    """Run students.validate_student. Returns (cleaned, None) or ({}, err)."""
    try:
        return students.validate_student(form), None
    except students.ValidationError as exc:
        return {}, str(exc)
