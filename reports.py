"""
reports.py
----------
Read-only reporting + Excel export for the Smart Attendance System.

Responsibilities:
    * Validate filter inputs (date range, class, student_id, status).
    * Stream attendance rows from the workbook through the active
      filters with bounded memory and a hard result cap.
    * Build a standalone .xlsx export that mirrors the on-screen
      results, in constant memory (openpyxl write_only mode).

Security + memory notes:
    * All inputs are parsed from strings into typed values inside
      `parse_filters` and rejected with a user-friendly ReportError
      on any invalid input. Strings never reach openpyxl raw.
    * Reads use openpyxl read_only=True with row-streaming. Memory
      stays flat regardless of workbook size.
    * Writes use openpyxl write_only=True so an export of 50k rows
      uses the same RAM as 50 rows (rows stream straight to the zip).
    * Hard caps: HTML view limited to MAX_HTML_ROWS, export limited
      to MAX_EXPORT_ROWS — defends against accidental DoS or memory
      blowup if the workbook ever grows huge.
    * Date range capped at MAX_RANGE_DAYS to bound query cost.
    * Output filename for export is built only from validated dates
      and a server-generated timestamp — no user-controlled bytes.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Iterable, Iterator, Optional

from openpyxl import Workbook, load_workbook

import database


# --- Limits -----------------------------------------------------------------

MAX_HTML_ROWS: int = 5_000
MAX_EXPORT_ROWS: int = 50_000
MAX_RANGE_DAYS: int = 366  # one full year + leap allowance


# --- Validation primitives --------------------------------------------------

# Same whitelists used elsewhere — keep validation rules in one place
# would be nicer (a `validation.py` module) but for the project's
# current scope, redefining here avoids cross-module imports.
_STUDENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_CLASS_RE = re.compile(r"^[\w .\-/]{1,32}$", re.UNICODE)

# Status is a closed set; "All" means "no status filter".
_VALID_STATUSES = {"All", "Present", "Absent"}

# Enrollment filter — operates on the parent Students sheet of the
# active workbook. "yes" = only attendance rows from students whose
# EnrolledNextYear is "Yes"; "no" = the opposite; None = no filter.
_VALID_ENROLLED = {"all", "yes", "no"}


class ReportError(ValueError):
    """Raised when a filter input is invalid."""


@dataclass(frozen=True)
class Filters:
    """Validated filter values used by the query and export paths."""
    date_from: date
    date_to: date
    class_filter: Optional[str]   # None = all classes
    student_id: Optional[str]     # None = all students
    status: Optional[str]         # None = all statuses
    enrolled_filter: Optional[str] = None   # None / "yes" / "no"


# --- Filter parsing ---------------------------------------------------------

def parse_filters(raw: dict) -> Filters:
    """
    Validate and normalize a dict of raw form/query values into Filters.

    Defaults:
        date_from: today
        date_to:   today
        class:     None (all)
        student:   None (all)
        status:    None (all)
    """
    today = date.today()

    date_from = _parse_date(raw.get("date_from"), default=today, field="From date")
    date_to   = _parse_date(raw.get("date_to"),   default=today, field="To date")

    if date_from > date_to:
        raise ReportError("'From' date must be on or before 'To' date.")
    if (date_to - date_from).days > MAX_RANGE_DAYS:
        raise ReportError(
            f"Date range too large (max {MAX_RANGE_DAYS} days)."
        )

    class_filter = _normalize_choice(
        raw.get("class_filter"), _CLASS_RE, "Class", allow_blank=True,
    )
    student_id = _normalize_choice(
        raw.get("student_id"), _STUDENT_ID_RE, "StudentID", allow_blank=True,
    )

    status = (raw.get("status") or "").strip()
    if not status or status == "All":
        status = None
    elif status not in _VALID_STATUSES:
        raise ReportError(f"Invalid status: {status!r}.")

    enrolled = (raw.get("enrolled_filter") or "").strip().lower()
    if not enrolled or enrolled == "all":
        enrolled_filter = None
    elif enrolled in _VALID_ENROLLED:
        enrolled_filter = enrolled
    else:
        raise ReportError(f"Invalid enrolled filter: {enrolled!r}.")

    return Filters(
        date_from=date_from,
        date_to=date_to,
        class_filter=class_filter,
        student_id=student_id,
        status=status,
        enrolled_filter=enrolled_filter,
    )


def _parse_date(raw, *, default: date, field: str) -> date:
    if raw is None or str(raw).strip() == "":
        return default
    try:
        return date.fromisoformat(str(raw).strip())
    except ValueError as exc:
        raise ReportError(f"{field} must be in YYYY-MM-DD format.") from exc


def _normalize_choice(raw, pattern: re.Pattern, label: str,
                      *, allow_blank: bool) -> Optional[str]:
    if raw is None:
        return None
    value = str(raw).strip()
    if not value or value.lower() == "all":
        return None if allow_blank else value
    if not pattern.match(value):
        raise ReportError(f"Invalid {label}.")
    return value


# --- Streaming query --------------------------------------------------------

def query_rows(filters: Filters,
               *, max_rows: int = MAX_HTML_ROWS) -> tuple[list[dict], bool]:
    """
    Return (rows, truncated) for the given filters.

    `truncated` is True iff the result was capped at max_rows. Callers
    can show a "showing first N" notice in that case.
    """
    rows: list[dict] = []
    truncated = False

    for row in _iter_matching_rows(filters):
        if len(rows) >= max_rows:
            truncated = True
            break
        rows.append(row)

    return rows, truncated


def summarize(rows: Iterable[dict]) -> dict:
    """Cheap aggregates for the report header card."""
    rows = list(rows) if not isinstance(rows, list) else rows
    unique_students = {r["StudentID"] for r in rows if r.get("StudentID")}
    unique_classes = {r["Class"] for r in rows if r.get("Class")}
    unique_dates = {r["Date"] for r in rows if r.get("Date")}
    return {
        "total": len(rows),
        "unique_students": len(unique_students),
        "unique_classes": len(unique_classes),
        "unique_dates": len(unique_dates),
    }


def available_classes() -> list[str]:
    """Distinct class values from the Students sheet, sorted."""
    classes: set[str] = set()
    with database.get_lock():
        wb = load_workbook(database.get_db_path(), read_only=True)
        try:
            ws = wb[database.STUDENTS_SHEET]
            for row in ws.iter_rows(min_row=2, values_only=True):
                if not row or len(row) < 3:
                    continue
                cls = row[2]
                if cls:
                    classes.add(str(cls).strip())
        finally:
            wb.close()
    return sorted(classes)


# --- Export -----------------------------------------------------------------

def export_xlsx_bytes(filters: Filters) -> tuple[bytes, str]:
    """
    Build an .xlsx export as bytes for filtered rows.

    Returns (data, filename). Uses write_only mode so memory stays
    flat regardless of result size, capped at MAX_EXPORT_ROWS.
    """
    wb = Workbook(write_only=True)
    try:
        ws = wb.create_sheet(title="Attendance")
        ws.append(list(database.ATTENDANCE_HEADERS))

        written = 0
        truncated = False
        for row in _iter_matching_rows(filters):
            if written >= MAX_EXPORT_ROWS:
                truncated = True
                break
            ws.append([row.get(h, "") for h in database.ATTENDANCE_HEADERS])
            written += 1

        # Optional truncation footer in a second sheet so it's discoverable
        # without contaminating the data sheet.
        if truncated:
            meta = wb.create_sheet(title="_meta")
            meta.append(["truncated", "True"])
            meta.append(["max_rows", MAX_EXPORT_ROWS])

        buf = io.BytesIO()
        wb.save(buf)
        data = buf.getvalue()
    finally:
        wb.close()

    filename = _safe_export_filename(filters)
    return data, filename


def _safe_export_filename(filters: Filters) -> str:
    """
    Server-built filename. Never includes user-controlled strings.

    When the active workbook has an AcademicYear value in its Settings
    sheet, it's prepended so downloads from different years don't
    overwrite each other in the admin's Downloads folder.
    """
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    year_prefix = _safe_year_prefix()
    return (
        f"{year_prefix}attendance_{filters.date_from.isoformat()}_"
        f"to_{filters.date_to.isoformat()}_{stamp}.xlsx"
    )


_FILENAME_SAFE_RE = re.compile(r"[^A-Za-z0-9_\-]+")


def _safe_year_prefix() -> str:
    """
    Return 'YYYY-YYYY_' if the active workbook reports a recognisable
    academic year via its Settings sheet, else ''. Filename-safety is
    enforced by stripping anything outside [A-Za-z0-9_-].
    """
    try:
        settings = database.get_settings()
    except Exception:
        return ""
    year = (settings.get("AcademicYear") or "").strip()
    if not year:
        return ""
    clean = _FILENAME_SAFE_RE.sub("", year)
    return f"{clean}_" if clean else ""


# --- Internal: row iterator -------------------------------------------------

def _iter_matching_rows(filters: Filters) -> Iterator[dict]:
    """
    Stream attendance rows matching `filters` from the active workbook.

    Holds the DB lock for the duration so a concurrent writer cannot
    interleave a partial save mid-iteration. Workbook handle is closed
    in finally to prevent file handle leaks.

    When `filters.enrolled_filter` is set, the Students sheet of the
    same workbook is consulted once to build an allowed-StudentID set;
    attendance rows whose StudentID is not in that set are skipped.
    Both sheets live in the SAME active year file, so this is naturally
    year-scoped — no cross-year mixing.
    """
    headers = database.ATTENDANCE_HEADERS
    df = filters.date_from
    dt = filters.date_to
    cls = filters.class_filter
    sid = filters.student_id
    status = filters.status
    enrolled = filters.enrolled_filter

    with database.get_lock():
        wb = load_workbook(database.get_db_path(), read_only=True)
        try:
            allowed_ids = _enrolled_id_set(wb, enrolled) if enrolled else None

            ws = wb[database.ATTENDANCE_SHEET]
            for raw in ws.iter_rows(min_row=2, values_only=True):
                if not raw or raw[0] is None:
                    continue

                row = dict(zip(headers, raw))
                row_date = _normalize_date(row.get("Date"))
                if row_date is None:
                    continue

                if row_date < df or row_date > dt:
                    continue
                if cls and str(row.get("Class") or "").strip() != cls:
                    continue
                if sid and str(row.get("StudentID") or "").strip() != sid:
                    continue
                if status and str(row.get("Status") or "").strip() != status:
                    continue
                if allowed_ids is not None and \
                        str(row.get("StudentID") or "").strip() not in allowed_ids:
                    continue

                # Normalize Date back to ISO string for templating/export.
                row["Date"] = row_date.isoformat()
                yield row
        finally:
            wb.close()


def _enrolled_id_set(wb, want: str) -> set[str]:
    """
    Return the set of StudentIDs in the Students sheet whose
    EnrolledNextYear value matches the filter ("yes" → only enrolled,
    "no" → only not enrolled). Operates on the workbook handle already
    held by the caller — no extra disk I/O.
    """
    sheet_name = database.STUDENTS_SHEET
    if sheet_name not in wb.sheetnames:
        return set()

    ws = wb[sheet_name]
    headers = [c.value for c in ws[1]]
    try:
        id_col   = headers.index("StudentID")
        flag_col = headers.index("EnrolledNextYear")
    except ValueError:
        return set()

    truthy = ("yes", "y", "true", "t", "1", "on", "enrolled")
    want_enrolled = (want == "yes")
    out: set[str] = set()
    for raw in ws.iter_rows(min_row=2, values_only=True):
        if not raw or len(raw) <= max(id_col, flag_col):
            continue
        sid = raw[id_col]
        if not sid:
            continue
        val = raw[flag_col]
        is_enrolled = (
            val is True or
            (isinstance(val, str) and val.strip().lower() in truthy)
        )
        if is_enrolled == want_enrolled:
            out.add(str(sid).strip())
    return out


def _normalize_date(value) -> Optional[date]:
    """Accept date / datetime / 'YYYY-MM-DD' string and return a date or None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None


# --- Backward-compatible alias (per AGENTS.md "Functions Required") --------

def export_report(filters: Optional[Filters] = None) -> tuple[bytes, str]:
    """
    Alias of export_xlsx_bytes that defaults to "today, all classes" so
    a caller following AGENTS.md's "export_report()" signature works
    without constructing a Filters object first.
    """
    if filters is None:
        filters = parse_filters({})
    return export_xlsx_bytes(filters)
