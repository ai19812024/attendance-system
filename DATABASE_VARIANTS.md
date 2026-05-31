# Database Variants — Roadmap

> **Status — 2026-05-28**
>
> Active variant: **Excel** (today's default). **SQLite** is the next planned local upgrade (`PARKED.md` item P-3).
>
> **PARKED for later phases — do not start without a trigger event from `PARKED.md`:**
> - **MS Access adapter** (§3) — only worth building if a paying school deployment requests LAN multi-machine without going cloud.
> - **Supabase / Postgres cloud adapter** (§5) — only worth building once we have ≥ 3 paying customers asking for multi-campus / SaaS.
>
> The Protocol design in §1 is intentionally still here as a finished blueprint, because pulling it out as soon as a trigger fires saves a sprint of design work.

Today the Software uses an Excel workbook (`attendance_<year>.xlsx`) as its only persistence backend. This document plans three additional variants and the **single adapter Protocol** that lets every variant ship from the same codebase:

| Variant | Best for | Concurrency | Networked | Backup |
|---------|----------|-------------|-----------|--------|
| **Excel** (current) | Single-machine, ≤ 500 students, simplest install | Process-wide lock | No | Copy .xlsx |
| **MS Access** | Small schools already on Office; LAN multi-machine | Native (~10 concurrent writes) | Yes (SMB share) | Copy .accdb |
| **SQLite** ⭐ recommended local default | Single machine but want real SQL, concurrency, indexes | WAL-mode, dozens of writes/sec | No | `.backup` cmd |
| **Supabase (Postgres)** | Multi-campus / multi-tenant SaaS | Thousands of writes/sec | Yes (HTTPS) | Managed PITR |

---

## 1. The adapter Protocol

Create `database/base.py` with a typed `Protocol` that every backend implements. Existing call sites in `students.py`, `attendance.py`, `absences.py`, `calendar_mod.py`, `idcard.py`, `auth.py` and `reports.py` switch from `import database` (current god-module) to:

```python
from database import store   # picks the adapter based on env
```

```python
# database/base.py
from typing import Protocol, Optional, Iterable

class StorageAdapter(Protocol):
    # -- Students -----------------------------------------------------------
    def list_students(self, *, only_enrolled: bool = False) -> list[dict]: ...
    def get_student(self, sid: str) -> Optional[dict]: ...
    def add_student(self, cleaned: dict) -> None: ...
    def update_student(self, sid: str, cleaned: dict) -> dict: ...
    def delete_student(self, sid: str) -> bool: ...

    # -- Attendance ---------------------------------------------------------
    def list_attendance(self, day: str) -> list[dict]: ...
    def mark_attendance(self, sid: str, day: str, ts: str) -> dict: ...
    def report_attendance(self, **filters) -> Iterable[dict]: ...

    # -- Absences -----------------------------------------------------------
    def list_absences(self, **filters) -> list[dict]: ...
    def create_absence(self, payload: dict) -> dict: ...
    def transition_absence(self, aid: str, status: str, note: str) -> dict: ...
    def add_absence_note(self, aid: str, text: str) -> dict: ...

    # -- Calendar -----------------------------------------------------------
    def get_working_days(self) -> tuple[str, ...]: ...
    def set_working_days(self, days: list[str]) -> tuple[str, ...]: ...
    def list_calendar_entries(self, start: str, end: str) -> list[dict]: ...
    def upsert_calendar_entry(self, **kwargs) -> dict: ...
    def remove_calendar_entry(self, day: str) -> bool: ...

    # -- Settings -----------------------------------------------------------
    def get_settings(self) -> dict: ...
    def set_setting(self, key: str, value: str) -> None: ...

    # -- Year management ---------------------------------------------------
    def list_years(self) -> list[dict]: ...
    def switch_year(self, year_name: str) -> None: ...
    def create_year(self, year_name: str) -> dict: ...

    # -- Backup ------------------------------------------------------------
    def backup(self, dest_dir: str) -> str: ...
    def restore(self, src: str) -> None: ...
```

Dispatch:

```python
# database/__init__.py
import os
def _pick():
    kind = os.environ.get("ATTENDANCE_STORAGE", "excel").lower()
    if kind == "excel":    from .excel_adapter    import ExcelAdapter    as A
    elif kind == "access": from .access_adapter   import AccessAdapter   as A
    elif kind == "sqlite": from .sqlite_adapter   import SqliteAdapter   as A
    elif kind == "supabase" or kind == "postgres":
                           from .postgres_adapter import PostgresAdapter as A
    else:
        raise RuntimeError(f"Unknown ATTENDANCE_STORAGE={kind!r}")
    return A()

store = _pick()
```

Existing 40-test suite (`tests/test_idcard.py`) plus an adapter-conformance suite (`tests/test_storage_protocol.py`) will validate that every backend behaves identically.

---

## 2. Excel adapter (current behaviour)

Refactor the existing `database.py` into `database/excel_adapter.py`. **No behaviour change.** This is the lift-and-shift step.

Risks:
- Module import side effects (BASE_DIR computation, ensure-sheets-on-import) must stay.
- File-system layout (`attendance_<year>.xlsx`, `active_year.txt`, `static/`) is unchanged.

Effort: ~2 days.

---

## 3. MS Access adapter

```
pip install pyodbc
```

Connection string:

```
DRIVER={Microsoft Access Driver (*.mdb, *.accdb)};
DBQ=C:\\AttendanceData\\attendance_2025_2026.accdb;
```

Schema: one table per sheet, primary key on `StudentID` / `AbsenceID` / `EventID` etc. Foreign keys where appropriate (`Attendance.StudentID → Students.StudentID`). Same column names as the Excel sheets — keeps the row dicts identical.

**Concurrency**: Access supports ~10 simultaneous writers over a SMB share. Beyond that the lock-file contention degrades quickly. Recommend the Postgres variant for > 5 concurrent teachers.

**Backup**: ship a "Backup database" tray entry that runs `COPY attendance.accdb` after a quiesce. Restore is a file copy back into the data directory.

Effort: ~5 days, mostly DDL + schema migrator that imports an existing `.xlsx` into a new `.accdb`.

---

## 4. SQLite adapter (recommended local default for v2)

```
pip install sqlite-utils   # or stdlib sqlite3
```

Layout:

```sql
CREATE TABLE students (
    StudentID TEXT PRIMARY KEY,
    Name TEXT NOT NULL,
    Class TEXT NOT NULL,
    ParentName TEXT NOT NULL,
    Phone TEXT NOT NULL,
    ParentEmail TEXT,
    DateOfBirth TEXT,
    AddressLine1 TEXT, …,
    EnrolledNextYear INTEGER NOT NULL DEFAULT 0,
    Barcode TEXT,
    CreatedAt TEXT NOT NULL DEFAULT (datetime('now')),
    UpdatedAt TEXT
);
CREATE TABLE attendance (
    StudentID TEXT NOT NULL,
    Date TEXT NOT NULL,
    Time TEXT NOT NULL,
    Status TEXT NOT NULL,
    PRIMARY KEY(StudentID, Date),
    FOREIGN KEY(StudentID) REFERENCES students(StudentID) ON DELETE CASCADE
);
CREATE TABLE settings (Key TEXT PRIMARY KEY, Value TEXT);
CREATE TABLE absences (…); CREATE TABLE absence_events (…);
CREATE TABLE calendar (Date TEXT PRIMARY KEY, Kind TEXT, Label TEXT, CreatedAt TEXT, CreatedBy TEXT);
-- enable WAL mode for safe concurrent reads:
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;
```

**Pros**: zero-install (built into Python), real SQL, indices, joins, dozens of writes/sec, atomic transactions.
**Cons**: still single-machine.

**Migration**: a one-shot importer reads every workbook in the data dir and replays rows into the SQLite DB. Idempotent — running twice produces no duplicates.

Effort: ~7 days.

---

## 5. Supabase / Postgres adapter

The cloud variant. Postgres + Supabase Auth + Row-Level Security gives us proper multi-tenant isolation, managed backups (PITR), real-time subscriptions, and a generous free tier for the first thousand active students per month.

### 5.1 Schema (multi-tenant)

```sql
CREATE TABLE tenants (
    tenant_id UUID PRIMARY KEY,
    name      TEXT NOT NULL,
    plan      TEXT NOT NULL DEFAULT 'starter',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE students (
    tenant_id UUID NOT NULL REFERENCES tenants(tenant_id),
    student_id TEXT NOT NULL,
    name TEXT NOT NULL,
    …
    PRIMARY KEY (tenant_id, student_id)
);

-- Row-level security
ALTER TABLE students ENABLE ROW LEVEL SECURITY;
CREATE POLICY tenant_isolation ON students
    USING (tenant_id = (auth.jwt() ->> 'tenant_id')::uuid);
```

Every other table gets the same `tenant_id` + RLS policy. Supabase enforces the JWT claim at the gateway, so a teacher at school A literally cannot read school B's data no matter what query they craft.

### 5.2 Auth migration

Use Supabase Auth instead of `users.json`:

- Email + password (built-in).
- TOTP MFA (built-in).
- SSO (Google Workspace, Azure AD) for paid plans (built-in).
- Passwordless magic links for parents (built-in).

`auth.py` becomes a thin wrapper around `supabase.auth.sign_in_with_password(…)` and the existing `@require_role` decorator reads the role from the JWT claim.

### 5.3 Real-time

Supabase exposes Postgres `LISTEN/NOTIFY` over WebSocket. The attendance dashboard can subscribe to `INSERT ON attendance` and push live present-count updates without polling.

### 5.4 Backup

Supabase manages daily backups + Point-in-Time-Recovery on paid plans. Operator-initiated CSV/Excel export remains available.

### 5.5 Region selection

Operators pick a region at signup (eu-west, ap-south, us-east, sa-east) — data does not leave that region. Standard Contractual Clauses are available for non-adequate destinations.

Effort: ~3 weeks for adapter + migration tooling + auth swap.

---

## 6. Migration tooling

Each adapter exports a one-shot `migrate_from(source_adapter)` method. Operators upgrading from Excel to SQLite, or from SQLite to Supabase, run a single CLI command:

```
attendance-cli migrate --from excel --to sqlite
attendance-cli migrate --from sqlite --to supabase --tenant-id=<uuid>
```

The migration:
1. Stops the running Software.
2. Snapshots the source (read-only).
3. Streams rows in batches of 1 000, validates each against the target schema.
4. Writes a `migration-<timestamp>.log` with row counts per table.
5. Switches `ATTENDANCE_STORAGE=<new>` in `app.env`.
6. Restarts the Software.

Rollback: restore the source snapshot, flip the env var back, restart.

---

## 7. Test matrix (adapter conformance)

`tests/test_storage_protocol.py` parametrizes a single class over every adapter. **Same test, four backends.** No adapter ships until the entire matrix is green:

| Test | Excel | Access | SQLite | Postgres |
|------|:-----:|:------:|:------:|:--------:|
| Add + read student | | | | |
| Update student preserves CreatedAt | | | | |
| Mark attendance — dedupe per day | | | | |
| Concurrent writes (10 threads) | n/a (single-process) | | | |
| Transaction rollback on error | n/a | | | |
| Calendar override priority over weekly | | | | |
| Backup / restore round-trip | | | | |
| 10 000-row report finishes < 2 s | n/a | | | |

---

## 8. Pricing impact (vendor perspective)

| Tier | Variant | Monthly cost to vendor | Suggested SKU price |
|------|---------|------------------------|---------------------|
| Starter | Excel / SQLite (local) | $0 | $99 / school / year |
| Pro | Access (LAN) | $0 | $249 / school / year |
| Cloud Starter | Supabase free tier | ~$0 up to 500 active students | $9 / student / year |
| Cloud Pro | Supabase Pro | $25 + usage | $14 / student / year |
| Cloud Enterprise | Dedicated Postgres + private region | $300+ | custom |

Numbers are illustrative; calibrate during pricing research.

---

## 9. Recommended sequencing

1. **Now** — Excel (live).
2. **Sprint 1** — extract `StorageAdapter` Protocol; existing module becomes `excel_adapter.py`. **No user-visible change.**
3. **Sprint 2** — ship SQLite adapter + migrator. Default for new installs.
4. **Sprint 3** — ship Access adapter (small-school upsell).
5. **Sprint 4** — ship Supabase adapter + multi-tenant SaaS portal.

Each step is independently shippable; the Protocol guarantees the 40-test idcard suite (and the future storage-conformance suite) remains green throughout.
