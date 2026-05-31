# Smart Attendance System

## Overview
A simple barcode/QR-based attendance system for schools or classes using:
- Python Flask (backend)
- Excel (.xlsx) as database
- QR Code scanning via USB scanner
- Bootstrap frontend

---

## Core Purpose
Automate student attendance marking using QR codes scanned at entry points. System logs attendance into Excel in real time.

---

## Tech Stack
- Backend: Flask (Python)
- Database: Excel (pandas + openpyxl)
- Frontend: HTML + Bootstrap 5
- QR Generation: qrcode library
- Scanner: USB QR scanner (keyboard emulation)

---

## Core Workflow
1. Admin adds student
2. System generates QR code for student ID
3. QR printed on ID card
4. Student scans QR at entry
5. Scanner sends StudentID to system
6. System logs attendance in Excel
7. Prevent duplicate attendance per day

---

## Excel Structure

### Students Sheet
- StudentID
- Name
- Class
- ParentName
- Phone
- Barcode

### Attendance Sheet
- StudentID
- Name
- Class
- Date
- Time
- Status

---

## Key Rules
- No duplicate attendance per student per day
- QR stores only StudentID (not sensitive data)
- System must work offline locally
- Keep implementation simple and modular
- Excel file auto-created if missing

---

## UI Requirements
- Clean Bootstrap UI
- Separate pages:
  - Admin
  - Attendance
  - Reports
- Scanner input must auto-focus

---

## Development Phases
1. Student management + Excel setup
2. QR generation system
3. Attendance scanning system
4. Reporting + export
5. UI polishing

---

## Important Constraints
- Avoid complex frameworks beyond Flask
- Keep code beginner-friendly
- Use modular Python files
- Maintain readability over optimization

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- For codebase questions, first run `graphify query "<question>"` when graphify-out/graph.json exists. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
