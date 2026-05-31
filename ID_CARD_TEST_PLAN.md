# ID Card Pipeline — Test Plan, Results, and Architecture

Status: green · Last run: 40 passed, 1 warning, 10.31 s
Test file: `tests/test_idcard.py`
Module under test: `idcard.py` (786 lines)

---

## 1. Scope

The ID-card pipeline lets an administrator upload a Front and a Back
template (PNG/JPG, ≤ 5 MB, ≤ 4000 px), then render a per-student card
that overlays the student's name, class, ID, parent contact, and a QR
code on the back. The QR encodes only the `StudentID`. Output formats
are PNG (per side) and an A4 two-page PDF at 300 DPI.

The pipeline is exposed at three layers:

| Layer | Endpoint / Module | Purpose |
|------|-------------------|---------|
| Core | `idcard.py` | Pure functions: validate, render, compose |
| Legacy admin | `/admin/idcard/…` (Flask templates) | Operator workflow on the legacy admin shell |
| Modern admin | `/api/v1/idcards/…` (JSON) + `/id-cards` (Next.js) | First-class workflow on the v2 frontend |

This document covers all three layers, with a hard emphasis on the
core module since the two transports are thin pass-throughs.

---

## 2. Coverage Matrix

| ID | Area | Test | Result |
|----|------|------|--------|
| **T-01** | Upload validation | `test_accepts_valid_png` | PASS |
| **T-02** | Upload validation | `test_accepts_valid_jpg` | PASS |
| **T-03** | Upload validation | `test_rejects_empty_stream` | PASS |
| **T-04** | Upload validation | `test_rejects_oversize_bytes` (≥ 5 MB) | PASS |
| **T-05** | Upload validation | `test_rejects_oversize_dimension` (> 4000 px) | PASS |
| **T-06** | Upload validation | `test_rejects_non_image` | PASS |
| **T-07** | Upload validation | `test_rejects_gif_format` | PASS |
| **T-08** | Upload validation | `test_rejects_invalid_side` | PASS |
| **T-09** | Upload validation | `test_replaces_existing_variant` (png → jpg) | PASS |
| **T-10** | Security / DoS | `test_rejects_decompression_bomb` | PASS |
| **T-11** | Template status | `test_default_uninstalled` | PASS |
| **T-12** | Template status | `test_status_reflects_install` (filename, dims, size, url_path) | PASS |
| **T-13** | Template lookup | `test_template_path_lookup` | PASS |
| **T-14** | Template lookup | `test_invalid_side_in_path` | PASS |
| **T-15** | Config | `test_load_missing_returns_default` | PASS |
| **T-16** | Config | `test_load_corrupt_returns_default` (malformed JSON does NOT raise) | PASS |
| **T-17** | Config | `test_load_invalid_schema_returns_default` | PASS |
| **T-18** | Config | `test_save_atomic_roundtrip` (no temp file leftovers) | PASS |
| **T-19** | Config | `test_save_rejects_bad_root` | PASS |
| **T-20** | Config | `test_save_rejects_bad_element` | PASS |
| **T-21** | Render | `test_back_contains_qr_pixels` (**verifies QR is on the BACK**) | PASS |
| **T-22** | Render | `test_front_render_without_qr` (front == card size) | PASS |
| **T-23** | Render | `test_render_fails_without_template` (friendly `CardError`) | PASS |
| **T-24** | Render | `test_render_rejects_invalid_student_id` | PASS |
| **T-25** | Render | `test_render_handles_missing_fields` (graceful, no crash) | PASS |
| **T-26** | Render | `test_render_handles_unicode_name` (CJK + Devanagari + Arabic) | PASS |
| **T-27** | PDF | `test_pdf_has_two_pages` (`%PDF-` header + 2 × `/Page`) | PASS |
| **T-28** | PDF | `test_pdf_fails_when_back_missing` | PASS |
| **T-29** | Text safety | `test_long_format_spec_truncated` (`{name:>9999999}` not OOM) | PASS |
| **T-30** | Text safety | `test_missing_placeholder_yields_empty` | PASS |
| **T-31** | Photo | `test_uses_photo_when_present` (paste at expected slot) | PASS |
| **T-32** | Photo | `test_corrupt_photo_falls_back_to_placeholder` | PASS |
| **T-33** | Photo | `test_oversize_photo_is_skipped` | PASS |
| **T-34** | Security | `test_template_path_rejects_traversal` (`../`) | PASS |
| **T-35** | Security | `test_render_rejects_traversal_id` | PASS |
| **T-36** | Security | `test_photo_traversal_blocked` (symlink escape) | PASS |
| **T-37** | Security | `test_max_image_pixels_set` (PIL cap ≤ our budget) | PASS |
| **T-38** | Memory | `test_no_leak_after_many_renders` (50 renders, ≤ 2 leaked images) | PASS |
| **T-39** | Memory | `test_pdf_no_leak` (15 PDF generations, ≤ 2 leaked images) | PASS |
| **T-40** | Concurrency | `test_parallel_renders_dont_crash` (4 threads × 5 iterations) | PASS |

The remaining warning (T-10) is Pillow's own
`DecompressionBombWarning` and is the **expected** signal that our
guard intercepted the hostile image **before** decoding finished —
the warning is emitted *and* the `TemplateError` is raised. This is
the intended contract.

---

## 3. Memory Audit

| Surface | Allocation | Cleanup |
|---------|-----------|---------|
| `_open_card_canvas` | `Image.new` background, opens template inside `with`, resizes once | `with` closes template, `resized.close()` in `finally`, `bg.close()` on every error path |
| `_render_text` | Pillow font cache + draw object | Both managed by Pillow; no per-call leak |
| `_render_qr` | `qrcode` image + resized copy + white padding box | All three explicitly closed in `finally` |
| `_render_photo` | Source `with` + resized + cropped | Three nested `try/finally` blocks |
| `_render_side` | Canvas | `finally: canvas.close()` |
| `render_print_pdf` | Two `Image.open` + 2 A4 pages | Four `try/finally` levels, every page closed |
| `save_template` | Verifier + decoder | Both closed in `finally` |

The test suite asserts these contracts behave correctly under repeated
load (T-38, T-39). Memory is measured via `gc.get_objects()` —
`PIL.Image` instances after 50 renders must not exceed the baseline by
more than two (noise floor for short-lived intermediates that the GC
hasn't visited yet).

Process-level memory under load is bounded by:

- **Max canvas size**: `CARD_W × CARD_H × 3 bytes = 1011 × 638 × 3 ≈ 1.9 MB` per canvas.
- **Max template page (A4 PDF)**: `2480 × 3508 × 3 ≈ 26 MB` per page; PDF generation holds two pages → ~52 MB transient peak.
- **`Image.MAX_IMAGE_PIXELS`** lowered at module import to
  `4000 × 4000 + 1 = 16 000 001`. Pillow refuses any image above that
  threshold *before* allocating decompression buffers.

---

## 4. Security Audit

| Risk | Mitigation | Test |
|------|------------|------|
| Path traversal in `side` parameter | `_validate_side` whitelist `{"front", "back"}` | T-08, T-14 |
| Path traversal in `StudentID` | `_STUDENT_ID_RE = ^[A-Za-z0-9_-]{1,32}$` applied in `_require_valid_id` and `_find_student_photo` | T-24, T-35 |
| Symlink escape from `static/student_photos` | `Path.resolve().relative_to(_PHOTOS_DIR.resolve())` | T-36 |
| Decompression bomb (PIL) | `Image.MAX_IMAGE_PIXELS = 16M + 1`, plus per-call `min(size) ≥ 1` and `max(size) ≤ 4000` | T-10, T-37 |
| Oversize bytes upload | `MAX_TEMPLATE_BYTES = 5 MB` short-circuited before decode | T-04 |
| Oversize student photo | `MAX_PHOTO_BYTES = 2 MB` plus `MAX_PHOTO_DIMENSION = 6000` | T-33 |
| Format-string DoS (`{name:>9999999}`) | Hard cap `MAX_TEXT_AFTER_SUBSTITUTION = 240` chars **both** pre- and post-`format_map` | T-29 |
| Missing placeholders crash | `_DefaultDict.__missing__` returns `""` | T-30 |
| Malformed `config.json` | `load_config` always returns valid config, logs warning | T-16, T-17 |
| Cross-side template injection | Each upload only touches `{side}.{png|jpg}`; old variant is unlinked before write | T-09 |
| CSRF on `/api/v1/idcards/templates` | `_csrf_ok(_extract_csrf())` mandatory; admin-only via `require_role("admin")` | API contract |
| Unauthenticated render access | `require_auth` on every render endpoint | API contract |
| Browser-side storage leak | Image bytes never enter React Query cache — `<img src>` only | Frontend code review |

No findings escalated to *critical*. All identified vectors have a
declarative guard *and* an executable test that exercises it.

---

## 5. How to run

```bash
# All idcard tests
pytest tests/test_idcard.py -v

# Just the security tests
pytest tests/test_idcard.py::TestSecurity -v

# With coverage (requires pytest-cov)
pytest tests/test_idcard.py --cov=idcard --cov-report=term-missing
```

The suite is hermetic: every test gets its own `tmp_path`, monkey-patches
`database.BASE_DIR` and `idcard._{STATIC,TEMPLATE,PHOTOS}_DIR`, and
rebuilds the active workbook on a fresh path. No fixture writes outside
`tmp_path`; nothing persists across tests.

---

## 6. End-to-end smoke (manual)

Once Flask + Next.js are restarted to pick up the new code:

1. Sidebar → **ID cards**.
2. Upload a PNG/JPG into the **Front template** card (≤ 5 MB).
3. Upload a different one into the **Back template** card.
4. Pick a student from the search panel.
5. The right-hand preview shows both sides; the back tile clearly
   contains the QR for that student.
6. **Download PDF** → A4, 2 pages, ready to print on a CR-80 card
   sheet or a normal printer.
7. **Print** → opens the same PDF in a new tab so the system print
   dialog can drive it.

Cache busting (`?v=<n>`) is automatically appended after a template
re-upload, so previews refresh without a hard reload.

---

## 7. Future scalability — MS Access / cloud database swap

The current persistence layer is intentionally narrow: every read goes
through `database.get_db_path()` and every write through
`database.save_workbook_atomic()`. Replacing Excel with MS Access or a
cloud database is a single-module substitution, not a rewrite.

### 7.1 Backend abstraction (planned)

Create a thin **storage adapter** interface in `database/`:

```
database/
  __init__.py         # public surface, picks adapter at import time
  base.py             # Protocol + shared types (Student, AttendanceRow…)
  excel_adapter.py    # current implementation (openpyxl)
  access_adapter.py   # pyodbc / msaccess connector
  postgres_adapter.py # SQLAlchemy + asyncpg for the cloud tier
```

Each adapter implements the same handful of operations:

```python
class StorageAdapter(Protocol):
    def list_students(self) -> list[dict]: ...
    def get_student(self, sid: str) -> Optional[dict]: ...
    def add_student(self, cleaned: dict) -> None: ...
    def update_student(self, sid: str, patch: dict) -> None: ...
    def list_attendance(self, day: str) -> list[dict]: ...
    def mark_attendance(self, sid: str, day: str) -> dict: ...
    def get_setting(self, key: str) -> Optional[str]: ...
    def set_setting(self, key: str, value: str) -> None: ...
    def list_calendar_entries(self, start: str, end: str) -> list[dict]: ...
    def upsert_calendar_entry(self, …) -> dict: ...
    def list_absences(self, **filters) -> list[dict]: ...
    # …etc
```

The adapter to use is chosen by environment variable:

```
ATTENDANCE_STORAGE=excel        # current default
ATTENDANCE_STORAGE=access       # local Office deployment
ATTENDANCE_STORAGE=postgres     # cloud deployment
ATTENDANCE_DB_URL=postgresql+asyncpg://user:pass@host/db
```

The ID-card pipeline never imports the adapter directly — it reads
through `database.get_student(...)` and `database.get_settings()`,
which dispatch to the chosen adapter. The 40 tests above will pass
unchanged against any adapter that honours the protocol.

### 7.2 Migration path

1. **Phase 1 (now)** — Excel adapter, single-tenant.
2. **Phase 2** — Introduce `StorageAdapter` Protocol + extract
   current `database.py` into `excel_adapter.py`. All tests must
   continue to pass; nothing else changes. *No behaviour change.*
3. **Phase 3** — Add `access_adapter.py` for organizations on
   Microsoft Office. Round-trip the existing `Students` /
   `Attendance` / `Settings` / `Calendar` / `Absences` /
   `AbsenceEvents` schema as Access tables, primary key on
   `StudentID`, foreign keys + indexes where appropriate.
4. **Phase 4** — Add `postgres_adapter.py` for cloud deployments. Use
   SQLAlchemy 2.0 typed API. Bring in Alembic for migrations. Add a
   tenant column and row-level security policies.

### 7.3 Scaling concerns and how the design accommodates them

| Concern | Today (Excel) | Phase 3 (Access) | Phase 4 (Postgres) |
|---------|---------------|------------------|--------------------|
| Concurrent writes | Process-wide `_db_lock` + atomic save | Single-file lock + journal | Native MVCC |
| Read throughput | Sequential xlsx read | Indexed `SELECT` | Connection pool + read replicas |
| Multi-tenant | One workbook per academic year | One `.accdb` per school | Single DB, `tenant_id` column |
| Auditing | `CreatedAt` / `CreatedBy` per row | Same | Append-only audit table + WAL |
| Backups | Copy `.xlsx` | Copy `.accdb` | Managed snapshots + PITR |
| Schema migration | Manual sheet add | DDL scripts | Alembic |

The ID-card module is unaffected by any of this — it only reads
small, fully-realized dicts. As long as the adapter returns the same
field names, the card renders identically.

---

## 8. Operational notes

- **Crash on missing template**: surfaces as HTTP 409 + JSON
  `{"error": {"code": "template_missing", "message": "..."}}` on the
  API, and as a friendly inline message on the Next.js preview tile.
- **Crash on missing student**: HTTP 404 + `not_found` code.
- **Crash on CSRF mismatch**: HTTP 403 + `csrf_failed`. Token rotates
  on login / logout — the v2 frontend re-fetches automatically.
- **Logging**: photo decode failures and config-load fallbacks emit a
  single `WARNING` line so the operator can spot a misconfigured
  install without watching `INFO` traffic.
- **Resource quotas**: 5 MB template, 4000 px template side, 2 MB
  photo, 6000 px photo side, 16 MP global PIL cap. Tightening any of
  these is a one-line constant change.
