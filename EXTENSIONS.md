# Extensions & Upgrade Guide

This document describes how to **add new modules** to the Smart Attendance System and how to **upgrade an installed instance** safely. The system is intentionally factored so most additions are contained changes — backend blueprint + Next.js route group + storage migration — with no rewrites required.

---

## 1. Module contract

Every feature module lives under three locations:

| Concern        | Location                                                    | What goes here                                                |
|----------------|-------------------------------------------------------------|---------------------------------------------------------------|
| Server logic   | `<module>.py` at the project root (Python)                  | Business rules, validation, Excel I/O                         |
| JSON API       | `api_v1.py` — new blueprint route group `/api/v1/<module>/` | Thin layer that auth-gates and serialises                     |
| Web UI         | `apps/web/app/(admin)/<module>/`                            | Pages (page.tsx) that consume hooks from `lib/hooks.ts`       |
| Hooks + types  | `apps/web/lib/api.ts`, `apps/web/lib/hooks.ts`              | Typed client + React Query wrappers                           |
| Schema (opt.)  | `database.py::_ensure_sheets_exist` + migrator              | New Excel sheet + column-add migration                        |
| Nav (opt.)     | `apps/web/components/feature/shell/sidebar.tsx`             | A `{ label, href, Icon, roles }` entry                        |
| CLI (opt.)     | `manage.py` — new subparser                                 | Imports / clears / utility commands                           |

### Hard rules

1. **Versioned API** — everything ships under `/api/v1/`. If a breaking change is unavoidable, mount `/api/v2/` and serve both for one release.
2. **Role-gated by default** — every new endpoint uses `@require_role("admin", ...)`. If it should be public, justify it in a comment.
3. **CSRF on state-changers** — every `POST/PATCH/DELETE` checks `_csrf_ok(_extract_csrf())`.
4. **No new top-level dependencies** unless the existing stack genuinely can't do it. Loose lower bounds in `requirements.txt`, pin only after audit.
5. **Year-scoped reads** — never bypass `database.get_db_path()`. The active year is determined per request.
6. **Atomic writes** — use `database.save_workbook_atomic(wb)` instead of `wb.save()` directly.
7. **Backup before destruction** — if your CLI command deletes data, call `_maybe_backup(args, "<label>")` first (manage.py pattern).

### Skeleton — a new "Awards" module in 5 files

```text
awards.py
    list_awards(student_id=None) -> list[dict]
    create_award(*, student_id, title, ...) -> dict
    delete_award(award_id) -> bool

api_v1.py  (additions)
    @bp.get("/awards")                    @require_role("admin","teacher")
    @bp.post("/awards")                   @require_role("admin")
    @bp.delete("/awards/<award_id>")      @require_role("admin")

database.py  (one-line addition to _ensure_sheets_exist)
    if AWARDS_SHEET not in wb.sheetnames:
        ws = wb.create_sheet(AWARDS_SHEET)
        ws.append(["AwardID","StudentID","Title","Date","NotedBy"])

apps/web/lib/api.ts  (additions)
    awards: {
      list:   ()           => rawGet<{rows: Award[]}>("/awards"),
      create: (body)       => rawPost<Award>("/awards", body),
      delete: (id: string) => rawDelete<{ok:boolean}>(`/awards/${id}`),
    }

apps/web/lib/hooks.ts  (additions)
    export const useAwards = () => useQuery({
      queryKey: qk.awards(),
      queryFn: () => api.awards.list(),
    });

apps/web/app/(admin)/awards/page.tsx
    "use client";
    export default function AwardsPage() { ... }

apps/web/components/feature/shell/sidebar.tsx
    { label: "Awards", href: "/awards", Icon: Award, roles: ["admin","teacher"] }
```

That's the whole pattern. Look at how `absences` was added in v2.3 (commit `cce7460` direction) for a working reference.

---

## 2. Schema migrations

The Excel schema is migrated **on boot**, not on first request. `database.init_db()` does this; it's invoked from `app.create_app()`.

To add a new column to an existing sheet without breaking older data:

```python
# database.py
def _migrate_students_sheet(ws) -> bool:
    """Returns True iff the workbook needs to be saved after this call."""
    headers = [c.value for c in ws[1]]
    changed = False
    if "AwardCount" not in headers:
        ws.cell(row=1, column=len(headers) + 1, value="AwardCount")
        changed = True
    return changed
```

To add a whole sheet:

```python
ATTENDANCE_SHEET = "Attendance"
STUDENTS_SHEET   = "Students"
AWARDS_SHEET     = "Awards"

def _ensure_sheets_exist(path: Path) -> None:
    wb = load_workbook(path)
    if AWARDS_SHEET not in wb.sheetnames:
        ws = wb.create_sheet(AWARDS_SHEET)
        _write_headers(ws, ["AwardID","StudentID","Title","Date","NotedBy"])
        save_workbook_atomic(wb)
```

Migrations must be **idempotent**: a second boot with the same code is a no-op. Always check for existence first.

### Schema version

We don't keep a `_schema_version` row today. If the schema graph gets large enough to justify it, add this to the `Settings` sheet:

```
Key                Value
schema_version     7
```

Then gate each migrator on the previous version.

---

## 3. Upgrade pipeline

The supplied `upgrade.ps1` (described below) handles in-place updates of an installed system. It:

1. Snapshots the current workbook + `users.json` + `branding/` to `.backups/upgrade_<timestamp>/`.
2. Stops the running services (or backend if running standalone).
3. Replaces application binaries from a release archive while **preserving** the data directory.
4. Boots the new version with `--ATTENDANCE_MIGRATE_ON_BOOT=1` so `database.init_db()` runs.
5. Health-checks the upgraded instance.
6. Rolls back automatically if step 5 fails (the snapshot from step 1 is restored).

### Release archive layout

A release zip is what `build.ps1` produces under `dist\AttendanceSystem\`:

```
AttendanceSystem-1.0.0.zip
├── attendance-backend.exe
├── manage.exe
├── web/                       # next standalone bundle
├── templates/  static/
├── run.bat  stop.bat
├── VERSION.txt                # "1.0.0\n<timestamp>"
└── CHANGES.txt                # human-readable highlights for this version
```

`upgrade.ps1` accepts either a zip or an unpacked tree. It cross-checks `VERSION.txt` against the installed `VERSION.txt` so you can't accidentally re-apply the same release or downgrade.

### What gets preserved on upgrade

Anything outside the binary tree:

```
attendance_<year>.xlsx       (every academic-year workbook)
users.json                   (user roster + password hashes)
branding/                    (uploaded logo)
.backups/                    (manual + automatic snapshots)
.run/                        (PID files — cleared and restarted)
active_year.txt              (currently selected year)
static/student_photos/       (admin-uploaded student portraits, if any)
```

### What gets replaced

```
attendance-backend.exe       (or app.py + module sources in dev mode)
manage.exe
web/                         (next standalone bundle)
templates/  static/css|js    (frontend assets only — never student_photos)
*.py modules at project root
```

### Rolling back manually

Every snapshot directory under `.backups/upgrade_<timestamp>/` is a complete, ready-to-restore copy. If `upgrade.ps1` fails or you need to revert later:

```powershell
.\run.ps1 stop
# Replace the binaries with the previous release's tree, then:
robocopy .backups\upgrade_20260601T103000 . users.json *.xlsx /E
.\run.ps1
```

---

## 4. Compatibility promises

| Surface                        | Stability                                                                              |
|--------------------------------|----------------------------------------------------------------------------------------|
| `/api/v1/*` JSON contract      | Stable within a major version. New optional fields OK; removals require `/api/v2/`.    |
| Excel sheet names + columns    | Existing columns never renamed in place. New columns appended. Old columns deprecated by adding a `Deprecated_<name>` rename row in `Settings` if needed. |
| `users.json` shape             | Stable across all v3.x versions. New optional fields tolerated. Password-hash format is versioned by prefix (`pbkdf2_sha256$…`). |
| `manage.py` subcommands        | Stable args within a major version. New flags backward-compatible.                     |
| `.\run.ps1` subcommands        | Stable; new subcommands additive only.                                                 |
| Frontend routes (`/students` etc.) | Stable. Deep-link-safe.                                                            |
| Cookie name + format           | Stable.                                                                                |

### What "compatible" doesn't mean

- The visual design CAN change between minor versions (v3.1 → v3.2 swapped tokens).
- The internal Python module layout CAN change. If you `import students` from outside this project, you're on your own.
- Dependencies CAN be bumped. Pin in your fork if you need long-term stability.

---

## 5. Module-development quickstart

```powershell
# 1. Boot the dev shell — both backend + frontend are watching.
.\run.ps1

# 2. Add your *.py module. Flask auto-reloads on save in debug mode.
#    Set ATTENDANCE_DEBUG=1 before run.ps1 to get auto-reload.
$Env:ATTENDANCE_DEBUG = '1'
.\run.ps1 backend     # restart backend with debug

# 3. Wire your routes in api_v1.py. Hit them with the test client:
python - <<'PY'
from app import app
c = app.test_client()
c.get('/api/v1/csrf')
r = c.get('/api/v1/your-route')
print(r.status_code, r.get_json())
PY

# 4. Add the page in apps/web/app/(admin)/<module>/page.tsx.
#    Next.js dev hot-reloads on save.

# 5. Type-check before commit:
cd apps\web ; npm run typecheck
```

---

## 6. Future enhancement queue (suggested priorities)

These are concrete next features that fit the contract above without architectural changes:

- **Awards / merits** — recognise students; surfaces on detail page + reports.
- **Communications log** — record every WhatsApp / SMS / email sent, searchable.
- **Bulk QR re-issue** — when a student loses their card, generate a fresh code and invalidate the old.
- **Holiday calendar** — flag certain days as non-school-days so reports don't penalise.
- **Attendance percentage report** — per-student aggregate over a term.
- **Substitution log** — who covered which class.
- **Lockdown drills** — separate event log distinct from attendance.
- **Mobile teacher app** — React Native shell pointing at the same `/api/v1/*` endpoints.

Each of these is roughly **4-12 hours** of work using the skeleton in section 1.

---

## 7. Anti-patterns to avoid

- **Hard-coded school name** in components — read it from `useTenant()`. Single source of truth is the Excel Settings sheet.
- **New `/admin/*` HTML routes** — the legacy Bootstrap admin is being retired. New work goes in the Next.js UI.
- **Bypassing CSRF** — even for an internal admin tool. Cookies + a CSRF token is the whole protection envelope.
- **Storing secrets in code** — env vars only. The Meta WhatsApp token is the model; treat anything similar the same way.
- **Wide-open file uploads** — always cap the byte count and allow-list extensions (see `database.save_logo` for the pattern).
- **Breaking the public schema** — appending columns is fine; renaming is not. Promote to `/api/v2/` if necessary.
