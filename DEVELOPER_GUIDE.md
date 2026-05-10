# Developer Guide — Smart Attendance System

Technical reference for developers maintaining or extending the system.

---

## Table of Contents

1. [Architecture Overview](#architecture-overview)
2. [Module Reference](#module-reference)
3. [Data Flow](#data-flow)
4. [Security Patterns](#security-patterns)
5. [Memory Management](#memory-management)
6. [Error Handling](#error-handling)
7. [Testing](#testing)
8. [Performance Tuning](#performance-tuning)
9. [Debugging](#debugging)
10. [Contributing](#contributing)

---

## Architecture Overview

### Layered Architecture

```
┌─────────────────────────────────────┐
│     Flask Web App (app.py)          │  Routes, CSRF, session management
│     - Routes (HTTP endpoints)       │
│     - CSRF protection               │
│     - Error handling                │
└──────────────┬──────────────────────┘
               │
      ┌────────┴──────────────────────────────┐
      │                                       │
      ▼                                       ▼
┌──────────────────┐        ┌────────────────────┐
│  Business Logic  │        │  External APIs     │
│  - students.py   │        │  - whatsapp.py     │
│  - attendance.py │        │  - Meta Cloud API  │
│  - reports.py    │        └────────────────────┘
│  - imports.py    │
│  - cards.py      │
└────────┬─────────┘
         │
         ▼
┌──────────────────────────────────────┐
│  Data Layer (database.py)            │  Excel (.xlsx) file operations
│  - Read/write Excel                  │
│  - Stream processing                 │
│  - Validation                        │
└──────────────────────────────────────┘
         │
         ▼
┌──────────────────────────────────────┐
│  File System                         │  Attendance Excel, QR codes
│  - attendance_system.xlsx            │
│  - static/qrcodes/*.png              │
└──────────────────────────────────────┘
```

### Request Flow

```
User Request → Flask Route → CSRF Check → Business Logic → Database → Response
                    │
                    ├─→ Input Validation
                    ├─→ Auth Check (if needed)
                    ├─→ Process
                    └─→ Error Handling
```

---

## Module Reference

### `app.py` — Flask Application

**Responsibility:** HTTP routing, CSRF protection, request/response handling

**Key Functions:**
```python
create_app()              # App factory (creates Flask app)
register_routes(app)      # Register all routes
get_csrf_token()          # Generate/retrieve session CSRF token
csrf_ok(submitted)        # Validate CSRF token (constant-time)
io_bytes(data)            # Wrap bytes in BytesIO for send_file
```

**Routes by Category:**

| Route | Method | Purpose |
|-------|--------|---------|
| `/` | GET | Home page |
| `/healthz` | GET | Liveness check |
| `/admin` | GET | Student admin panel |
| `/admin/add` | POST | Add single student |
| `/admin/import` | POST | Bulk import students |
| `/admin/sample.xlsx` | GET | Download sample template |
| `/admin/sample.csv` | GET | Download sample CSV |
| `/attendance` | GET | Attendance scanner page |
| `/attendance/scan` | POST | Process QR scan |
| `/attendance/today` | GET | JSON list of today's attendance |
| `/reports` | GET | Attendance reports |
| `/reports/export.xlsx` | GET | Export attendance to Excel |
| `/reports/birthdays` | GET | Birthday list |
| `/reports/birthdays/export.xlsx` | GET | Export birthdays to Excel |
| `/reports/birthdays/cards.zip` | GET | Download birthday cards |
| `/whatsapp` | GET | WhatsApp dashboard |
| `/admin/whatsapp/test` | POST | Test WhatsApp connection |
| `/admin/whatsapp/send-birthday` | POST | Send one birthday message |
| `/admin/whatsapp/send-batch` | POST | Batch send birthdays |

---

### `database.py` — Excel Database Layer

**Responsibility:** All Excel file operations

**Key Functions:**
```python
init_db()                   # Create Excel file if missing
get_db_path()               # Return Path to .xlsx file
_get_workbook(mode)         # Load workbook (read or write)
_ensure_sheets(ws)          # Ensure required sheets exist
_read_sheet_data()          # Stream rows from Excel
_append_to_sheet()          # Append row to sheet
```

**Key Notes:**
- **Read mode:** `read_only=True` (stream, constant memory)
- **Write mode:** `write_only=True` (stream, constant memory)
- **Sheet names:** "Students", "Attendance" (hardcoded)
- **Column headers:** Defined at module level
- **Error handling:** Graceful handling of missing/corrupt files

---

### `students.py` — Student Management

**Responsibility:** Student CRUD, DOB handling, QR generation

**Key Functions:**
```python
validate_student(form_data)         # Validate + clean student data
add_student(student_dict)           # Insert into database
list_students_with_dob()            # Get all students with DOB
get_student(student_id)             # Fetch one student
students_with_birthday_in_month(m)  # Filter by birth month
generate_qr_code(student_id)        # Create QR PNG file
```

**Validation Rules:**
- StudentID: `^[A-Za-z0-9_-]{1,32}$`
- Name: required, max 100 chars, printable only
- Class: max 32 chars, unicode word chars + space/dash/slash
- Phone: basic format, max 20 chars
- DOB: ISO format `YYYY-MM-DD`, valid date

**QR Generation:**
- Location: `static/qrcodes/{StudentID}.png`
- Format: PNG, ~200×200px
- Data: StudentID only (no PII)
- Generated on first add, reused on update

---

### `attendance.py` — Attendance Scanning

**Responsibility:** QR scan processing, duplicate prevention, logging

**Key Functions:**
```python
mark_attendance(student_id)   # Log attendance for student
list_today_attendance()       # Get today's scans
_check_duplicate(sid, date)   # Prevent duplicate same-day scans
```

**Logic:**
1. Parse StudentID from QR scan
2. Look up student in database
3. Check for duplicate (same StudentID, same date)
4. Log timestamp + status
5. Return result (present/duplicate/error)

---

### `reports.py` — Reporting & Export

**Responsibility:** Filtering, data retrieval, Excel export

**Key Functions:**
```python
parse_filters(request.args)      # Validate filter inputs
query_rows(filters)              # Stream filtered attendance rows
available_classes()              # Get unique class list
summarize(rows)                  # Compute summary stats
export_xlsx_bytes(filters)       # Generate Excel export
```

**Filter Types:**
- Date range (from/to): Max 366 days apart
- Class filter: Exact match or all
- StudentID filter: Exact match or all
- Status filter: Present, Absent, or all

**Memory Safety:**
- HTML view: limited to 5,000 rows (pagination warning)
- Excel export: limited to 50,000 rows
- Stream processing (no full file in memory)

---

### `imports.py` — Bulk Import

**Responsibility:** Parse Excel/CSV, validate rows, bulk insert

**Key Functions:**
```python
import_from_upload(filename, stream)  # Main entry point
sample_xlsx_bytes()                   # Generate sample Excel
sample_csv_bytes()                    # Generate sample CSV
```

**Process:**
1. Detect format (Excel or CSV)
2. Parse rows
3. Validate each row
4. Check for duplicates
5. Insert valid rows
6. Return summary (added, skipped, errors)

**Error Handling:**
- Parse errors (malformed rows): reported with row number
- Validation errors: reported with row number + reason
- Duplicates: skipped, reported count

---

### `cards.py` — Birthday Card Generation

**Responsibility:** PIL-based image rendering

**Key Functions:**
```python
render_card_png(student)       # Create single PNG card
render_cards_zip(students_iter)  # Create ZIP bundle
```

**Features:**
- Gradient background (pink → blue)
- Decorative balloons + confetti
- Student name + class + DOB
- High quality (1200×800px)
- Memory safe (close images explicitly)

**Font Handling:**
- Tries DejaVuSans, Arial, Liberation Sans in order
- Falls back to PIL default if none available

---

### `whatsapp.py` — WhatsApp Integration (NEW)

**Responsibility:** Meta Cloud API integration

**Key Functions:**
```python
send_text_message(body)             # Send raw text to group
send_birthday_message(name, class)  # Send birthday message (template or fallback)
send_image_message(url, caption)    # Send image with caption
send_birthdays_batch(students)      # Batch send (memory safe)
test_connection()                   # Test API connectivity
```

**Security:**
- Token from environment variables (never hardcoded)
- Input sanitization (control char removal, length cap)
- Timeout on all requests (15s max)
- Retry logic (exponential backoff)
- Rate limit awareness (detect 429, stop + warn)

**Memory Safety:**
- Process one student per iteration
- Free resources immediately after send
- No buffering of message list
- Explicit cleanup in exception handlers

**Error Handling:**
- ConfigError: Credentials missing
- SendError: Transmission failed
- RateLimitError: Throttled by Meta
- ValidationError: Invalid input

---

## Data Flow

### Student Signup Flow

```
Admin Form / Import File
    ↓
Input Validation (students.py::validate_student)
    ↓
Check Duplicate StudentID
    ↓
Insert into Excel (database.py::_append_to_sheet)
    ↓
Generate QR Code (students.py::generate_qr_code)
    ↓
Success Flash Message
```

### Attendance Scan Flow

```
USB QR Scanner sends StudentID
    ↓
POST /attendance/scan
    ↓
CSRF Check
    ↓
Parse StudentID
    ↓
Look up Student (database.py)
    ↓
Check Duplicate (same StudentID, same date)
    ↓
Log Attendance (database.py::_append_to_sheet)
    ↓
Return JSON (present / duplicate / error)
    ↓
UI Updates with result
```

### Report Generation Flow

```
User selects filters (date, class, student_id)
    ↓
Parse Filters (reports.py::parse_filters)
    ↓
Validate filter values
    ↓
Query Excel (database.py, stream mode)
    ↓
Filter in memory (only matching rows)
    ↓
Cap to 5k rows (HTML view)
    ↓
Render template
```

### WhatsApp Send Flow

```
User clicks "Send This Month"
    ↓
CSRF Check
    ↓
Fetch students with birthdays (students.py)
    ↓
whatsapp.send_birthdays_batch(students)
    ↓
For each student:
    - Build message
    - Call Meta API
    - Handle retry/rate limit
    - Log result
    - Sleep 2s (rate limit safe)
    ↓
Return summary (sent, failed, rate_limited)
    ↓
Flash message + JSON response
```

---

## Security Patterns

### CSRF Protection

```python
# Generate token
token = secrets.token_urlsafe(32)
session["_csrf_token"] = token

# Validate token (constant-time)
import secrets
secrets.compare_digest(expected, submitted)  # Defeats timing attacks
```

**Why constant-time?**
- Prevents timing-based token guessing
- Takes same time whether token matches or not
- Prevents attacker from narrowing down token via timing side channel

### Input Validation Pattern

```python
def validate_student(form_data):
    """Validate all fields, raise ValidationError on any issue."""
    errors = []
    
    # Type check
    student_id = form_data.get("StudentID", "").strip()
    if not student_id:
        errors.append("StudentID required")
    elif not _STUDENT_ID_RE.match(student_id):
        errors.append("StudentID invalid format")
    
    # ... more checks ...
    
    if errors:
        raise ValidationError("; ".join(errors))
    
    return {
        "StudentID": student_id,
        "Name": name,
        # ... other fields ...
    }
```

**Pattern:**
1. Get + strip user input
2. Check type/format with regex
3. Collect all errors
4. Raise exception with all errors at once (don't fail on first)

### Secure API Calls

```python
# ✅ Good: timeout, handle timeout, retry with backoff
try:
    resp = requests.post(
        url,
        json=payload,
        headers=headers,
        timeout=15,  # Prevent hangs
    )
except requests.Timeout:
    # Retry with backoff
    time.sleep(backoff_seconds)
    # ... retry ...

# ❌ Bad: no timeout, no retry
resp = requests.post(url, json=payload)  # Could hang forever
```

### Credential Security

```python
# ✅ Good: from environment, masked in logs
token = os.environ.get("WHATSAPP_API_TOKEN")
logger.info(f"Using token {token[:10]}...")  # Log only first 10 chars

# ❌ Bad: hardcoded, logged fully
TOKEN = "ey..."  # In source code
logger.info(f"Token: {TOKEN}")  # Full token in logs
```

---

## Memory Management

### Stream Processing (Excel)

```python
# ✅ Good: stream reading (O(1) memory)
wb = load_workbook(path, read_only=True)
for row in ws.iter_rows(values_only=True):
    process(row)
    # Memory freed immediately after this iteration

# ❌ Bad: load all (O(n) memory)
data = [list(row) for row in ws.iter_rows()]  # Load all into list
for row in data:
    process(row)
```

**Memory usage:** O(1) vs O(n) where n = number of rows

### Resource Cleanup

```python
# ✅ Good: explicit cleanup
img = Image.new("RGB", (1200, 800))
try:
    # ... draw on image ...
    buf = BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
finally:
    img.close()  # Free PIL resources

# ❌ Bad: rely on garbage collection
img = Image.new("RGB", (1200, 800))
# ... draw ...
return img  # PIL resources not freed until GC runs
```

**Impact:** In batch operations, resources held much longer

### Batch Processing Pattern

```python
# ✅ Good: process one at a time, free resources
for student in students:
    result = process(student)  # O(1) memory per iteration
    # Result is freed/stored here
    # Don't accumulate results in memory

# ❌ Bad: accumulate all results
results = []
for student in students:
    result = process(student)
    results.append(result)  # O(n) memory as n grows
return results
```

---

## Error Handling

### Exception Hierarchy

```python
# Base exception
class ValidationError(ValueError):
    """User input is invalid."""

class ScanError(ValidationError):
    """Scanner input invalid."""

class WhatsAppError(Exception):
    """WhatsApp operation failed."""

class ConfigError(WhatsAppError):
    """Credentials missing."""

class SendError(WhatsAppError):
    """Transmission failed."""

class RateLimitError(WhatsAppError):
    """Rate limited by API."""
```

### Exception Handling in Routes

```python
@app.route("/endpoint", methods=["POST"])
def endpoint():
    try:
        # Step 1: Validate input
        data = validate_input(request.form)
    except ValidationError as exc:
        flash(str(exc), "danger")  # User-friendly message
        return redirect(url_for("home"))
    
    try:
        # Step 2: Process
        result = process(data)
    except ExpectedError as exc:
        app.logger.warning(f"Expected error: {exc}")  # Log for debugging
        flash("Something went wrong.", "danger")
        return redirect(url_for("home"))
    except Exception:
        app.logger.exception("Unexpected error")  # Log stack trace
        flash("Internal error.", "danger")
        return redirect(url_for("home")), 500
    
    return jsonify(result)
```

---

## Testing

### Unit Testing Pattern

```python
def test_validate_student():
    """Test student validation."""
    
    # ✅ Valid input
    valid = {
        "StudentID": "S001",
        "Name": "Alice",
        "Class": "10A",
        "Phone": "+1234567890",
        "DateOfBirth": "2010-03-15",
    }
    result = validate_student(valid)
    assert result["StudentID"] == "S001"
    
    # ✅ Invalid input (missing field)
    invalid = {"Name": "Alice"}  # Missing StudentID
    with pytest.raises(ValidationError):
        validate_student(invalid)
    
    # ✅ Invalid format
    invalid = {"StudentID": "bad@id"}  # Invalid char
    with pytest.raises(ValidationError):
        validate_student(invalid)
```

### Integration Testing

```python
def test_attendance_workflow(client):
    """Test full attendance flow."""
    
    # Add student
    response = client.post("/admin/add", data={
        "StudentID": "S001",
        "Name": "Alice",
        "Class": "10A",
        "Phone": "+1234567890",
        "DateOfBirth": "2010-03-15",
        "csrf_token": get_csrf_token(client),
    })
    assert response.status_code == 302  # Redirect
    
    # Scan attendance
    response = client.post("/attendance/scan", json={
        "StudentID": "S001",
        "csrf_token": get_csrf_token(client),
    })
    assert response.status_code == 200
    assert response.json["status"] == "present"
    
    # View reports
    response = client.get("/reports")
    assert b"S001" in response.data
```

---

## Performance Tuning

### Common Bottlenecks

| Bottleneck | Cause | Fix |
|-----------|-------|-----|
| Excel load slow | Full workbook in memory | Use `read_only=True` + streaming |
| ZIP generation slow | Rendering images serially | Already optimal (can't parallelize) |
| Reports timeout | Too many rows | Increase `MAX_HTML_ROWS` or use export |
| WhatsApp slow | API latency + retry | Already uses exponential backoff |

### Profiling

```python
import cProfile
import pstats

# Profile a function
profiler = cProfile.Profile()
profiler.enable()

# ... code to profile ...

profiler.disable()
stats = pstats.Stats(profiler)
stats.sort_stats("cumulative")
stats.print_stats(20)  # Top 20 functions
```

### Optimization Checklist

- [ ] Use `read_only=True` for Excel reads
- [ ] Use `write_only=True` for Excel writes
- [ ] Stream rows instead of loading all
- [ ] Explicitly close PIL Images
- [ ] Limit result sets (5k HTML, 50k export)
- [ ] Cache class list (doesn't change often)
- [ ] Use indexes if adding database layer later

---

## Debugging

### Enable Debug Logging

```python
import logging

# In app.py
logging.basicConfig(
    level=logging.DEBUG,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

# Or for Flask
app.config["DEBUG"] = True
```

### Common Issues

**Issue: CSRF token validation fails**
```python
# Check: token in session?
print(session.get("_csrf_token"))

# Check: token matches?
print(csrf_ok("token_from_form"))
```

**Issue: WhatsApp message not sending**
```python
# Test config first
result = whatsapp.test_connection()
print(result)

# Check environment variables
import os
print(os.environ.get("WHATSAPP_API_TOKEN"))
```

**Issue: Excel file corrupted**
```python
# Check file integrity
from openpyxl import load_workbook
try:
    wb = load_workbook("attendance_system.xlsx")
    print("File OK")
except Exception as e:
    print(f"File corrupted: {e}")
```

---

## Contributing

### Code Style

- Use 4 spaces (not tabs)
- Follow PEP 8
- Type hints on public functions
- Docstrings on all functions
- Comments on non-obvious logic

### Commit Messages

```
[module] Brief description

Longer explanation if needed.

- Bullet point 1
- Bullet point 2
```

Example:
```
[whatsapp] Add exponential backoff retry logic

Implements retry with 1s, 2s, 4s delays to handle
temporary API failures. Detects rate limits (429)
and stops gracefully with warning.

- 3 retry attempts max
- Exponential backoff delays
- Rate limit awareness
```

### Testing Before Commit

```bash
# Compile check
python3 -m py_compile app.py whatsapp.py database.py

# Import check
python3 -c "import whatsapp; import app"

# Lint (optional)
pip install flake8
flake8 app.py whatsapp.py --max-line-length=100
```

---

## Further Reading

- `CLAUDE.md` — System design + constraints
- `WHATSAPP_SETUP.md` — WhatsApp setup details
- `FEATURES_SUMMARY.md` — User-facing feature list
- [Flask Docs](https://flask.palletsprojects.com/)
- [openpyxl Docs](https://openpyxl.readthedocs.io/)
- [Meta Cloud API Docs](https://developers.facebook.com/docs/whatsapp/)

---

**Last Updated:** May 9, 2026  
**Version:** 4b  
