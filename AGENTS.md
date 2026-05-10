# Smart Attendance System — Agent Execution Guide

This file defines step-by-step instructions for AI coding agents (Claude Code, Codex, Cursor AI).

---

# PHASE 1 — PROJECT SETUP

## Tasks:
- Create Flask app structure
- Initialize Excel database file
- Create folder structure
- Install dependencies

## Output:
- app.py
- attendance_system.xlsx
- requirements.txt
- basic Flask server running

---

# PHASE 2 — STUDENT MANAGEMENT

## Features:
- Add student form
- Save to Excel
- Display student list
- Generate unique StudentID if missing

## Excel Logic:
Append row to Students sheet.

---

# PHASE 3 — QR CODE GENERATION

## Rules:
- QR contains ONLY StudentID
- Save QR as PNG in static/qrcodes/

## Example:
Input:
STU001

Output QR:
STU001.png

---

# PHASE 4 — ATTENDANCE SYSTEM

## Flow:
1. Scanner inputs StudentID
2. System receives input via HTML form
3. Validate student exists in Excel
4. Check today's attendance
5. If not present → mark attendance
6. Save timestamp

---

## Duplicate Rule:
If record exists for same StudentID + same date:
- Do NOT insert
- Return "Already marked"

---

# PHASE 5 — REPORTING MODULE

## Features:
- Filter by date
- Filter by class
- Export Excel report
- View attendance history

---

# PHASE 6 — BACKEND LOGIC RULES

## Excel Handling:
- Use pandas + openpyxl
- Always read latest file before writing
- Never overwrite full sheet without backup

## Functions Required:
- load_students()
- add_student()
- generate_qr()
- mark_attendance()
- check_duplicate()
- export_report()

---

# PHASE 7 — UI REQUIREMENTS

- Bootstrap 5 only
- Responsive layout
- Simple forms
- Large input field for scanner page
- Auto-focus scanner input

---

# PHASE 8 — ERROR HANDLING

- Missing Excel file → auto-create
- Invalid StudentID → show error
- Duplicate scan → show warning
- File read/write errors → log safely

---

# PHASE 9 — PROJECT OUTPUT

Final system must:
- Run with `python app.py`
- Work offline
- Use Excel as single source of truth
- Support real-time scanning

---

# CODING RULES

- Keep functions small (<50 lines)
- Use clear naming conventions
- Separate routes, utils, templates
- Avoid unnecessary abstraction
- Comment key logic