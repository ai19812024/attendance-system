"""
students.py
-----------
Student-management logic for the Smart Attendance System.

Public API (used by routes, imports, idcard, attendance, reports):
    validate_student(form)                  -- form-wide validation
    list_students() / list_students_with_dob()
    get_student(student_id)
    add_student(cleaned)                    -- single insert
    add_students_bulk(cleaned_rows)         -- batch insert
    update_student(student_id, cleaned)     -- edit page save
    generate_qr(student_id) / qr_filename(student_id)
    students_with_birthday_in_month(month)
    students_with_birthday_on(target_date)
    calculate_age(dob) / format_age(dob)    -- Phase 8 age refactor
    format_address(student)                 -- multi-line postal address
    normalize_dob_cell(cell)                -- openpyxl date coercion
    load_students()                         -- AGENTS.md alias

Module-level data:
    FIELD_LIMITS                            -- single source of truth
                                              for HTML maxlength + pattern.

Schema (Phase 6 onward, 15-column Students sheet):
    StudentID, Name, Class, ParentName, Phone, Barcode, DateOfBirth,
    ParentEmail, AddressLine1, AddressLine2, ApartmentNumber, City,
    State, ZipCode, Country.

Security notes:
    * StudentID is restricted to [A-Za-z0-9_-]{1,32}, so it is always
      safe to use as a filename component (no path traversal possible).
    * All other fields are length-bounded and trimmed before storage.
    * The duplicate check + append both happen while holding
      database.get_lock(), so two concurrent requests cannot both
      win the race and create duplicate rows.
    * Address validation: optional in aggregate, but if any of the
      five required address fields is filled, all five are required.
    * DOB is stored as ISO YYYY-MM-DD; age is computed dynamically by
      calculate_age() so the displayed value advances each year with
      no stored field to update (CLAUDE.md / Phase 8).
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

# Email — pragmatic, NOT RFC 5322. Rejects whitespace + obvious garbage.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# --- Structured address rules ---------------------------------------------
# Length caps per field. Phase 6 introduced the structured layout so the
# data is reusable for mailing labels, parent comms, transport routing.
_ADDRESS_LINE_MAX  = 100
_APARTMENT_MAX     = 20
_CITY_MAX          = 60
_STATE_MAX         = 50
_COUNTRY_MAX       = 50

# Apartment / suite — letters, digits, dash, slash, hash, space.
_APARTMENT_RE = re.compile(r"^[A-Za-z0-9 /#\-]{1,20}$")

# City / State / Country — letters (incl. unicode), spaces, dot, hyphen,
# apostrophe. No digits — postal address city names don't contain them.
_CITY_RE    = re.compile(r"^[\w .\-']{1,60}$",  re.UNICODE)
_STATE_RE   = re.compile(r"^[\w .\-']{1,50}$",  re.UNICODE)
_COUNTRY_RE = re.compile(r"^[\w .\-']{1,50}$",  re.UNICODE)

# Zip / postal code — country-agnostic. Allows alphanumeric + space + hyphen,
# 3 to 12 characters total. Covers US 5/9, India 6, Canada A1A 1A1,
# UK SW1A 1AA, EU formats, etc.
_ZIPCODE_RE = re.compile(r"^[A-Za-z0-9 \-]{3,12}$")

# Address fields that, if any one is filled, force the others to be filled.
_ADDRESS_REQUIRED_FIELDS: tuple[str, ...] = (
    "AddressLine1", "City", "State", "ZipCode", "Country",
)
_ADDRESS_OPTIONAL_FIELDS: tuple[str, ...] = (
    "AddressLine2", "ApartmentNumber",
)
_ALL_ADDRESS_FIELDS: tuple[str, ...] = (
    _ADDRESS_REQUIRED_FIELDS + _ADDRESS_OPTIONAL_FIELDS
)


# --- Template-facing field metadata ----------------------------------------
#
# Single source of truth for per-field maxlengths and HTML pattern
# attributes. Forms render `maxlength="{{ field_limits.Name.max }}"`
# instead of literal numbers, so a future change to a Python regex
# automatically flows to the browser.
#
# The `pattern` value, when present, is the HTML regex (no anchors)
# usable inside `<input pattern="…">`. Server-side regexes are still
# the authoritative gate; these are belt-and-braces for client UX.
FIELD_LIMITS: dict[str, dict] = {
    "StudentID":       {"max": 32,  "pattern": _STUDENT_ID_RE.pattern.strip("^$")},
    "Name":            {"max": 64},
    "Class":           {"max": 32},
    "ParentName":      {"max": 64},
    "Phone":           {"max": 20,  "pattern": _PHONE_RE.pattern.strip("^$")},
    "ParentEmail":     {"max": 120},
    "DateOfBirth":     {"max": 10},       # ISO YYYY-MM-DD
    "AddressLine1":    {"max": _ADDRESS_LINE_MAX},
    "AddressLine2":    {"max": _ADDRESS_LINE_MAX},
    "ApartmentNumber": {"max": _APARTMENT_MAX,
                        "pattern": _APARTMENT_RE.pattern.strip("^$")},
    "City":            {"max": _CITY_MAX},
    "State":           {"max": _STATE_MAX},
    "ZipCode":         {"max": 12,  "pattern": _ZIPCODE_RE.pattern.strip("^$")},
    "Country":         {"max": _COUNTRY_MAX},
}

# Patterns above are derived directly from the authoritative compiled
# regexes at module load, so there is no separate constant for the
# self-check to compare against — the source IS the regex.


class ValidationError(ValueError):
    """
    Raised when a student field fails validation.

    The optional ``field`` attribute identifies the offending input so
    the admin form can re-render with that input highlighted instead of
    asking the operator to guess which one we rejected.
    """

    def __init__(self, message: str, field: Optional[str] = None) -> None:
        super().__init__(message)
        self.field: Optional[str] = field


def validate_student(form: dict) -> dict:
    """
    Trim and validate a dict of form fields. Returns a cleaned dict on
    success, or raises ValidationError with a user-friendly message.

    Required: StudentID, Name, Class, ParentName, Phone.
    Optional groups:
      * DateOfBirth (ISO YYYY-MM-DD, not future, year >= 1900)
      * ParentEmail (email format if present)
      * Mailing address — entire group is optional, but if ANY of the
        five required address fields is filled, ALL of them must be
        filled. AddressLine2 + ApartmentNumber are always optional.
    """
    keys = (
        "StudentID", "Name", "Class", "ParentName", "Phone",
        "DateOfBirth", "ParentEmail",
    ) + _ALL_ADDRESS_FIELDS
    cleaned = {key: (form.get(key) or "").strip() for key in keys}

    if not _STUDENT_ID_RE.match(cleaned["StudentID"]):
        raise ValidationError(
            "StudentID must be 1–32 characters: letters, digits, '-' or '_'.",
            field="StudentID",
        )
    if not _NAME_RE.match(cleaned["Name"]):
        raise ValidationError(
            "Name is required (max 64 characters).",
            field="Name",
        )
    if not _CLASS_RE.match(cleaned["Class"]):
        raise ValidationError(
            "Class is required (max 32 characters).",
            field="Class",
        )
    if not _NAME_RE.match(cleaned["ParentName"]):
        raise ValidationError(
            "Parent name is required (max 64 characters).",
            field="ParentName",
        )
    if not _PHONE_RE.match(cleaned["Phone"]):
        raise ValidationError(
            "Phone must be 6–20 digits/symbols.",
            field="Phone",
        )

    cleaned["DateOfBirth"]       = _validate_dob(cleaned["DateOfBirth"])
    cleaned["ParentEmail"]       = _validate_email(cleaned["ParentEmail"])
    cleaned.update(_validate_address_block(cleaned))
    cleaned["EnrolledNextYear"]  = _validate_enrolled(
        form.get("EnrolledNextYear")
    )

    return cleaned


# Truthy strings accepted from a checkbox / xlsx / csv. Anything else
# (incl. empty / None / "off") is "No".
_ENROLLED_TRUE: frozenset[str] = frozenset((
    "yes", "y", "true", "t", "1", "on", "enrolled",
))


def _validate_enrolled(raw) -> str:
    """
    Coerce a form / Excel value for EnrolledNextYear to "Yes" or "No".

    A bare HTML <input type=checkbox> is omitted from the POST body
    entirely when unchecked, so we treat None / "" / "off" / "false"
    as "No" without raising. Storage is "Yes" / "No" strings so the
    .xlsx remains human-readable.
    """
    if raw is True:
        return "Yes"
    if raw is False or raw is None:
        return "No"
    text = str(raw).strip().lower()
    return "Yes" if text in _ENROLLED_TRUE else "No"


def is_enrolled_next_year(student: dict) -> bool:
    """Boolean view of the EnrolledNextYear column for filters / UI."""
    if not student:
        return False
    return _validate_enrolled(student.get("EnrolledNextYear")) == "Yes"


def _validate_email(raw: str) -> str:
    """Optional. Empty string → "". Otherwise must look like an email."""
    if not raw:
        return ""
    if len(raw) > 120:
        raise ValidationError(
            "Parent email is too long (max 120 chars).",
            field="ParentEmail",
        )
    if not _EMAIL_RE.match(raw):
        raise ValidationError(
            "Parent email is not in a recognised format.",
            field="ParentEmail",
        )
    return raw.lower()


def _validate_address_block(cleaned: dict) -> dict:
    """
    Validate the structured address sub-record.

    Behavior:
        * If ALL seven address fields are blank → return them blank.
          The address is optional in aggregate.
        * Otherwise, every field in _ADDRESS_REQUIRED_FIELDS must be
          present and pass its per-field regex/length check.
        * AddressLine2 and ApartmentNumber are checked only when
          non-blank (length + character cap).
    """
    values = {f: (cleaned.get(f) or "").strip()
              for f in _ALL_ADDRESS_FIELDS}

    if not any(values.values()):
        return values  # whole address group skipped — fine.

    # Required fields — present and non-empty.
    for f in _ADDRESS_REQUIRED_FIELDS:
        if not values[f]:
            raise ValidationError(
                f"Address field '{_pretty_address_label(f)}' is required "
                f"when other address fields are filled.",
                field=f,
            )

    # Per-field syntactic checks.
    if len(values["AddressLine1"]) > _ADDRESS_LINE_MAX:
        raise ValidationError(
            f"Address line 1 is too long (max {_ADDRESS_LINE_MAX} chars).",
            field="AddressLine1",
        )
    if values["AddressLine2"] and len(values["AddressLine2"]) > _ADDRESS_LINE_MAX:
        raise ValidationError(
            f"Address line 2 is too long (max {_ADDRESS_LINE_MAX} chars).",
            field="AddressLine2",
        )
    if values["ApartmentNumber"] and not _APARTMENT_RE.match(values["ApartmentNumber"]):
        raise ValidationError(
            "Apartment / unit number must be 1–20 chars: letters, "
            "digits, dash, slash, hash, or space.",
            field="ApartmentNumber",
        )
    if not _CITY_RE.match(values["City"]):
        raise ValidationError(
            "City is required (max 60 characters).",
            field="City",
        )
    if not _STATE_RE.match(values["State"]):
        raise ValidationError(
            "State / province is required (max 50 characters).",
            field="State",
        )
    if not _ZIPCODE_RE.match(values["ZipCode"]):
        raise ValidationError(
            "ZIP / postal code must be 3–12 alphanumeric characters "
            "(spaces and hyphens allowed).",
            field="ZipCode",
        )
    if not _COUNTRY_RE.match(values["Country"]):
        raise ValidationError(
            "Country is required (max 50 characters).",
            field="Country",
        )

    # Strip non-printable control chars from line fields without
    # rejecting the whole submission (defensive).
    for field in ("AddressLine1", "AddressLine2"):
        values[field] = _strip_control(values[field])
    return values


def _strip_control(text: str) -> str:
    if not text:
        return ""
    return "".join(ch for ch in text if ch in "\t" or ord(ch) >= 32).strip()


def _pretty_address_label(field: str) -> str:
    """User-facing labels for address fields."""
    return {
        "AddressLine1":    "Address line 1",
        "AddressLine2":    "Address line 2",
        "ApartmentNumber": "Apartment number",
        "City":            "City",
        "State":           "State / province",
        "ZipCode":         "ZIP / postal code",
        "Country":         "Country",
    }.get(field, field)


def format_address(student: dict) -> str:
    """
    Return a multi-line postal-style address string for display, or
    "" if the student has no address recorded.

    Format is line-per-list-element so callers can either render each
    line in HTML (`format_address(s).splitlines()`) or feed the whole
    string into a mailing-label printer / parent-comm template.

    Layout:
        AddressLine1[, Apt <ApartmentNumber>]
        AddressLine2
        City, State  ZipCode
        Country
    """
    if not student:
        return ""
    line1 = (student.get("AddressLine1") or "").strip()
    line2 = (student.get("AddressLine2") or "").strip()
    apt   = (student.get("ApartmentNumber") or "").strip()
    city  = (student.get("City") or "").strip()
    state = (student.get("State") or "").strip()
    zipc  = (student.get("ZipCode") or "").strip()
    cnty  = (student.get("Country") or "").strip()

    if not any((line1, line2, apt, city, state, zipc, cnty)):
        return ""

    lines: list[str] = []
    if line1:
        lines.append(line1 + (f", Apt {apt}" if apt else ""))
    elif apt:
        lines.append(f"Apt {apt}")
    if line2:
        lines.append(line2)
    csz = ", ".join(p for p in (city, state) if p)
    if zipc:
        csz = (csz + "  " + zipc).strip() if csz else zipc
    if csz:
        lines.append(csz)
    if cnty:
        lines.append(cnty)
    return "\n".join(lines)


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
            "DateOfBirth must be in YYYY-MM-DD format.",
            field="DateOfBirth",
        ) from exc
    if parsed > date.today():
        raise ValidationError(
            "DateOfBirth cannot be in the future.",
            field="DateOfBirth",
        )
    if parsed.year < 1900:
        raise ValidationError(
            "DateOfBirth year must be 1900 or later.",
            field="DateOfBirth",
        )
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


# --- Age utility (Phase 8) --------------------------------------------------

def calculate_age(dob, *, today: Optional[date] = None) -> Optional[int]:
    """
    Compute age in whole years from a date of birth.

    Accepts:
        * datetime.date
        * datetime.datetime
        * ISO 'YYYY-MM-DD' string
        * None / "" → None
    Returns:
        int (>= 0) if the DOB is in the past or today; None otherwise
        (missing, malformed, future). Leap-day birthdays (Feb 29) are
        handled correctly by date comparison.

    `today` is injectable for unit testing; defaults to date.today() so
    that age refreshes automatically on every call as time moves on —
    no stored "Age" field anywhere, no annual manual edits.
    """
    if dob is None or dob == "":
        return None

    if isinstance(dob, datetime):
        born = dob.date()
    elif isinstance(dob, date):
        born = dob
    else:
        try:
            born = date.fromisoformat(str(dob).strip())
        except (TypeError, ValueError):
            return None

    ref = today if today is not None else date.today()
    if born > ref:
        return None  # future DOB → not a valid age

    years = ref.year - born.year
    # Subtract one if the birthday hasn't occurred this year yet.
    if (ref.month, ref.day) < (born.month, born.day):
        years -= 1
    return max(years, 0)


def format_age(dob, *, today: Optional[date] = None) -> str:
    """
    Render `calculate_age(dob)` as a UI string:
        * "12 years" when an age is known
        * "—" when no DOB / future DOB / malformed
    """
    age = calculate_age(dob, today=today)
    if age is None:
        return "—"
    return f"{age} years"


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
                        f"StudentID '{student_id}' already exists.",
                        field="StudentID",
                    )

            # Generate the QR after the dedup check so we don't leave a
            # stray PNG behind on duplicate-ID submissions.
            qr_path = generate_qr(student_id)

            ws.append(_row_for_schema(cleaned, qr_path.name))
            database.save_workbook_atomic(wb)
        finally:
            wb.close()

    return qr_path


def _row_for_schema(cleaned: dict, qr_filename_only: str) -> list:
    """
    Map a validated form dict + the QR PNG filename to the row order
    that matches database.STUDENTS_HEADERS exactly. Centralised here so
    every writer (single + bulk + future) always emits the same shape.
    """
    return [
        cleaned["StudentID"],
        cleaned["Name"],
        cleaned["Class"],
        cleaned["ParentName"],
        cleaned["Phone"],
        qr_filename_only,
        cleaned.get("DateOfBirth", ""),
        cleaned.get("ParentEmail", ""),
        cleaned.get("AddressLine1", ""),
        cleaned.get("AddressLine2", ""),
        cleaned.get("ApartmentNumber", ""),
        cleaned.get("City", ""),
        cleaned.get("State", ""),
        cleaned.get("ZipCode", ""),
        cleaned.get("Country", ""),
        cleaned.get("EnrolledNextYear", "No"),
    ]


# --- Update -----------------------------------------------------------------

# Columns that the edit page is allowed to overwrite. StudentID and
# Barcode are intentionally excluded — StudentID is the primary key
# and is encoded into the QR PNG filename, so changing either would
# break the link to the existing barcode and to historical attendance
# rows. Use a delete + re-add flow if a StudentID needs to change.
_EDITABLE_COLUMNS: tuple[str, ...] = (
    "Name", "Class", "ParentName", "Phone",
    "DateOfBirth", "ParentEmail",
    # Phase 6 — structured mailing address
    "AddressLine1", "AddressLine2", "ApartmentNumber",
    "City", "State", "ZipCode", "Country",
    # Phase 9 — re-enrollment flag
    "EnrolledNextYear",
)


def update_student(student_id: str, cleaned: dict) -> dict:
    """
    Update an existing student's editable fields in place.

    `student_id` selects the row (immutable). `cleaned` is a dict
    already passed through validate_student. Only columns in
    _EDITABLE_COLUMNS are written; StudentID and Barcode are never
    touched. Returns the row dict after the update.

    Raises ValidationError if the student does not exist.
    """
    sid = (student_id or "").strip()
    if not _STUDENT_ID_RE.match(sid):
        raise ValidationError("Invalid StudentID.")

    db_path = database.get_db_path()
    headers = database.STUDENTS_HEADERS

    with database.get_lock():
        wb = load_workbook(db_path)
        try:
            ws = wb[database.STUDENTS_SHEET]

            # Locate the row by StudentID. iter_rows yields tuples of
            # Cell objects when values_only=False, which lets us write
            # back into the same cells.
            target_row_idx = None
            for idx, row in enumerate(ws.iter_rows(min_row=2), start=2):
                if not row or row[0].value is None:
                    continue
                if str(row[0].value).strip() == sid:
                    target_row_idx = idx
                    break

            if target_row_idx is None:
                raise ValidationError(
                    f"StudentID '{sid}' not found."
                )

            # Header → column-index map (1-based for openpyxl).
            col_index = {h: i + 1 for i, h in enumerate(headers)}

            for field in _EDITABLE_COLUMNS:
                if field not in col_index:
                    continue
                ws.cell(
                    row=target_row_idx,
                    column=col_index[field],
                    value=cleaned.get(field, ""),
                )

            database.save_workbook_atomic(wb)

            # Reread the updated row to return.
            updated = {}
            for h, c in zip(
                headers,
                next(ws.iter_rows(
                    min_row=target_row_idx, max_row=target_row_idx,
                    values_only=True,
                )),
            ):
                updated[h] = c
            updated["DateOfBirth"] = normalize_dob_cell(
                updated.get("DateOfBirth")
            )
            return updated
        finally:
            wb.close()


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
    try:
        qr_path = QR_DIR / f"{student_id}.png"
        img.save(qr_path)
    finally:
        # The qrcode library returns a wrapper around a PIL.Image;
        # explicitly close so we don't keep a file handle on the
        # generated PNG (matters on Windows where openpyxl readers
        # otherwise race against this file).
        close = getattr(img, "close", None)
        if callable(close):
            close()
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

                ws.append(_row_for_schema(cleaned, qr_path.name))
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


def list_students_for_parent(parent_email: str) -> list[dict]:
    """
    Return student rows whose ParentEmail matches `parent_email`
    (case-insensitive). Drives the v2.5 parent portal — one row per
    child linked to the logged-in parent account.
    """
    if not parent_email:
        return []
    target = parent_email.strip().lower()
    matched: list[dict] = []
    for row in list_students_with_dob():
        email = (row.get("ParentEmail") or "").strip().lower()
        if email and email == target:
            matched.append(row)
    matched.sort(key=lambda r: (r.get("Class") or "", r.get("Name") or ""))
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


# --- Backward-compatible aliases (per AGENTS.md "Functions Required") ------
# These names are listed in AGENTS.md for agent integrators. They map to
# the canonical functions defined above so older scripts that follow the
# AGENTS.md vocabulary keep working.

def load_students() -> list[dict]:
    """Alias for list_students(). See AGENTS.md → "Functions Required"."""
    return list_students()
