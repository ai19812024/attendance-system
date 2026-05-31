"""
manage.py — operator CLI for data + user management.

Why a separate CLI: the v2 UI doesn't yet expose destructive operations
(clearing demo data, deleting users, factory reset). Putting them behind
a CLI is intentional — these are rare, high-blast-radius actions, and a
typed terminal command + an explicit "yes" prompt is the right friction
to keep them safe.

All commands take a backup of the current workbook + users.json before
making changes (under .backups/<timestamp>/), unless --no-backup is passed.

Usage:
    python manage.py status

    # Data — Students sheet + attendance log
    python manage.py clear-attendance       [--yes] [--no-backup]
    python manage.py clear-students         [--yes] [--no-backup]
    python manage.py delete-student ID      [--yes]
    python manage.py import-students FILE   [--no-backup]
    python manage.py factory-reset          [--yes] [--no-backup]

    # Users — admins / teachers / parents
    python manage.py list-users
    python manage.py add-user    EMAIL PASSWORD ROLE [--name "Full Name"]
    python manage.py reset-pw    EMAIL NEW_PASSWORD
    python manage.py delete-user EMAIL [--yes]

Roles: admin, teacher, parent, student.
The script is read-only safe — every destructive command prints a
preview and asks "type 'yes' to confirm" unless --yes is given.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

import auth
import database
import students


BASE_DIR = Path(__file__).resolve().parent
BACKUP_DIR = BASE_DIR / ".backups"


# ── helpers ───────────────────────────────────────────────────────────────

def _confirm(prompt: str, *, assume_yes: bool) -> bool:
    if assume_yes:
        return True
    sys.stdout.write(prompt + " Type 'yes' to confirm: ")
    sys.stdout.flush()
    return sys.stdin.readline().strip().lower() == "yes"


def _take_backup(label: str) -> Path:
    ts = datetime.now().strftime("%Y%m%dT%H%M%S")
    target = BACKUP_DIR / f"{ts}_{label}"
    target.mkdir(parents=True, exist_ok=True)
    # Snapshot the active workbook + users.json.
    db_path = database.get_db_path()
    if db_path.exists():
        shutil.copy2(db_path, target / db_path.name)
    users_path = auth.USERS_PATH
    if users_path.exists():
        shutil.copy2(users_path, target / users_path.name)
    print(f"  backup: {target}")
    return target


def _maybe_backup(args, label: str) -> None:
    if getattr(args, "no_backup", False):
        return
    _take_backup(label)


# ── status ─────────────────────────────────────────────────────────────────

def cmd_set_school(args) -> int:
    """Set the school name (or other allow-listed setting)."""
    key = args.key.strip()
    value = args.value
    _maybe_backup(args, f"set-setting-{key}")
    try:
        database.set_setting(key, value)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    print(f"  {key} = {value!r}")
    print(f"  refresh the browser to see the new branding")
    return 0


def cmd_set_logo(args) -> int:
    """Install a logo from a local file path."""
    src = Path(args.file).expanduser().resolve()
    if not src.exists():
        print(f"error: file not found: {src}", file=sys.stderr)
        return 2
    if src.suffix.lower() not in database.ALLOWED_LOGO_EXTS:
        print(
            f"error: extension {src.suffix!r} not allowed. "
            f"Use one of {', '.join(database.ALLOWED_LOGO_EXTS)}.",
            file=sys.stderr,
        )
        return 2
    payload = src.read_bytes()
    try:
        out = database.save_logo(payload, src.suffix)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"  installed: {out}")
    print(f"  size:      {len(payload)} bytes")
    print(f"  refresh the browser to see the new logo")
    return 0


def cmd_clear_logo(_args) -> int:
    if database.clear_logo():
        print("  cleared.")
        return 0
    print("  no logo was set.")
    return 0


def cmd_set_hero(args) -> int:
    """Install a login-page backdrop image from a local file path."""
    src = Path(args.file).expanduser().resolve()
    if not src.exists():
        print(f"error: file not found: {src}", file=sys.stderr)
        return 2
    if src.suffix.lower() not in database.ALLOWED_HERO_EXTS:
        print(
            f"error: extension {src.suffix!r} not allowed. "
            f"Use one of {', '.join(database.ALLOWED_HERO_EXTS)}.",
            file=sys.stderr,
        )
        return 2
    payload = src.read_bytes()
    try:
        out = database.save_hero(payload, src.suffix)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"  installed: {out}")
    print(f"  size:      {len(payload)} bytes")
    print(f"  visit /login to see the new backdrop")
    return 0


def cmd_clear_hero(_args) -> int:
    if database.clear_hero():
        print("  cleared.")
        return 0
    print("  no backdrop was set.")
    return 0


# ── v3.5 Calendar CLI ──────────────────────────────────────────────────

def cmd_set_working_days(args) -> int:
    """`set-working-days Mon,Tue,Wed,Thu,Fri` — replace weekly pattern."""
    import calendar_mod
    tokens = [t for t in (args.days or "").split(",") if t.strip()]
    try:
        canonical = calendar_mod.set_working_days(tokens)
    except calendar_mod.CalendarError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"  working days: {','.join(canonical)}")
    return 0


def cmd_add_holiday(args) -> int:
    """`add-holiday 2026-10-15 [--label 'Diwali']`."""
    import calendar_mod
    try:
        r = calendar_mod.add_holiday(args.date, label=args.label or "",
                                     created_by="cli")
    except calendar_mod.CalendarError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"  holiday: {r['date']}  {r['label'] or '(no label)'}")
    return 0


def cmd_mark_working(args) -> int:
    """`mark-working 2026-11-01 [--label 'Make-up']`."""
    import calendar_mod
    try:
        r = calendar_mod.mark_working(args.date, label=args.label or "",
                                      created_by="cli")
    except calendar_mod.CalendarError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"  override: {r['date']}  {r['label'] or '(no label)'}")
    return 0


def cmd_clear_calendar_entry(args) -> int:
    """`clear-calendar-entry 2026-10-15` — remove either kind of override."""
    import calendar_mod
    try:
        ok = calendar_mod.remove_entry(args.date)
    except calendar_mod.CalendarError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print("  removed." if ok else "  no entry on that date.")
    return 0


def cmd_list_calendar(_args) -> int:
    import calendar_mod
    days = calendar_mod.get_working_days()
    print(f"  working days: {','.join(days)}")
    rows = calendar_mod.list_entries()
    if not rows:
        print("  (no calendar overrides yet)")
        return 0
    print()
    print(f"  {'DATE':10}  {'KIND':8}  LABEL")
    for r in rows:
        print(f"  {r['Date']:10}  {r['Kind']:8}  {r['Label']}")
    return 0


def cmd_show_settings(_args) -> int:
    s = database.get_settings()
    if not s:
        print("(no settings — workbook missing or Settings sheet empty)")
        return 0
    w = max((len(k) for k in s), default=8)
    for k, v in sorted(s.items()):
        print(f"  {k.ljust(w)}  {v}")
    return 0


def cmd_backup(_args) -> int:
    """Take an on-demand snapshot under .backups/<timestamp>_manual/."""
    path = _take_backup("manual")
    # Prune snapshots older than 30 days to keep the folder bounded.
    cutoff = datetime.now().timestamp() - 30 * 24 * 3600
    pruned = 0
    if BACKUP_DIR.exists():
        for d in BACKUP_DIR.iterdir():
            if d.is_dir() and d.stat().st_mtime < cutoff:
                shutil.rmtree(d, ignore_errors=True)
                pruned += 1
    print(f"  snapshot: {path}")
    if pruned:
        print(f"  pruned:   {pruned} backup(s) older than 30 days")
    return 0


def cmd_status(_args) -> int:
    db = database.get_db_path()
    s_rows = students.list_students()
    user_rows = auth.list_all_users()
    settings = database.get_settings()
    print("Smart Attendance System — status")
    print(f"  School:          {settings.get('SchoolName', '(unset — run set-school)')}")
    print(f"  Active workbook: {db.name}")
    print(f"  Academic year:   {settings.get('AcademicYear', '?')}")
    print(f"  Students:        {len(s_rows)}")
    print(f"  Users:           {len(user_rows)}")
    by_role: dict[str, int] = {}
    for u in user_rows:
        by_role[u.get("role", "?")] = by_role.get(u.get("role", "?"), 0) + 1
    for role, n in sorted(by_role.items()):
        print(f"    {role:8s} {n}")
    return 0


# ── data ops ───────────────────────────────────────────────────────────────

def _open_active_workbook():
    from openpyxl import load_workbook
    return load_workbook(database.get_db_path())


def _clear_sheet_rows(ws) -> int:
    """Delete every row except the header. Returns the number removed."""
    n = max(0, ws.max_row - 1)
    if n:
        ws.delete_rows(2, n)
    return n


def cmd_clear_attendance(args) -> int:
    if not _confirm(
        "This wipes every row from the Attendance sheet for the ACTIVE year.",
        assume_yes=args.yes,
    ):
        print("aborted")
        return 1
    _maybe_backup(args, "clear-attendance")
    wb = _open_active_workbook()
    try:
        ws = wb["Attendance"]
        n = _clear_sheet_rows(ws)
        database.save_workbook_atomic(wb)
    finally:
        wb.close()
    print(f"  removed {n} attendance row(s)")
    return 0


def cmd_clear_students(args) -> int:
    if not _confirm(
        "This wipes every Student AND every Attendance row for the ACTIVE year.",
        assume_yes=args.yes,
    ):
        print("aborted")
        return 1
    _maybe_backup(args, "clear-students")
    wb = _open_active_workbook()
    try:
        ns = _clear_sheet_rows(wb["Students"])
        na = _clear_sheet_rows(wb["Attendance"])
        database.save_workbook_atomic(wb)
    finally:
        wb.close()
    # Remove generated QR code PNGs for the cleared students.
    qr_dir = getattr(students, "QR_DIR", None)
    qr_removed = 0
    if qr_dir and Path(qr_dir).exists():
        for png in Path(qr_dir).glob("*.png"):
            try:
                png.unlink()
                qr_removed += 1
            except OSError:
                pass
    print(f"  removed {ns} student(s), {na} attendance row(s), {qr_removed} QR PNG(s)")
    return 0


def cmd_delete_student(args) -> int:
    sid = args.student_id.strip()
    if not sid:
        print("error: student id required", file=sys.stderr)
        return 2
    row = students.get_student(sid)
    if row is None:
        print(f"  no student with id {sid!r}", file=sys.stderr)
        return 1
    if not _confirm(
        f"Delete student {sid} ({row.get('Name','?')}) and all their attendance?",
        assume_yes=args.yes,
    ):
        print("aborted")
        return 1
    _maybe_backup(args, f"delete-student-{sid}")
    wb = _open_active_workbook()
    try:
        students_ws = wb["Students"]
        att_ws = wb["Attendance"]

        # Find the student row by StudentID column.
        s_headers = [c.value for c in students_ws[1]]
        try:
            s_idx = s_headers.index("StudentID") + 1
        except ValueError:
            print("error: Students sheet missing StudentID column", file=sys.stderr)
            return 2
        for r in range(students_ws.max_row, 1, -1):
            if str(students_ws.cell(row=r, column=s_idx).value or "").strip() == sid:
                students_ws.delete_rows(r, 1)

        # And every attendance row for that StudentID.
        a_headers = [c.value for c in att_ws[1]]
        try:
            a_idx = a_headers.index("StudentID") + 1
        except ValueError:
            a_idx = None
        removed_att = 0
        if a_idx:
            for r in range(att_ws.max_row, 1, -1):
                if str(att_ws.cell(row=r, column=a_idx).value or "").strip() == sid:
                    att_ws.delete_rows(r, 1)
                    removed_att += 1

        database.save_workbook_atomic(wb)
    finally:
        wb.close()

    # Drop the QR code PNG too.
    qr_dir = getattr(students, "QR_DIR", None)
    if qr_dir:
        for ext in (".png", ".PNG"):
            p = Path(qr_dir) / f"{sid}{ext}"
            if p.exists():
                p.unlink(missing_ok=True)
    print(f"  removed student {sid} + {removed_att} attendance row(s)")
    return 0


def cmd_import_students(args) -> int:
    path = Path(args.file).expanduser().resolve()
    if not path.exists():
        print(f"error: file not found: {path}", file=sys.stderr)
        return 2
    _maybe_backup(args, f"import-{path.stem}")
    # Reuse the existing imports.py — it already handles xlsx + csv.
    import imports
    with path.open("rb") as fp:
        report = imports.import_from_upload(fp, path.name)
    print(f"  added:     {report.added}")
    print(f"  skipped:   {report.skipped}")
    if report.errors:
        print(f"  errors:    {len(report.errors)}")
        for e in report.errors[:5]:
            print(f"    - {e}")
        if len(report.errors) > 5:
            print(f"    ({len(report.errors) - 5} more)")
    return 0 if not report.errors else 1


def cmd_factory_reset(args) -> int:
    if not _confirm(
        "Factory reset DELETES every student, attendance row, AND every "
        "user except a fresh admin@school.local / change-me.",
        assume_yes=args.yes,
    ):
        print("aborted")
        return 1
    _maybe_backup(args, "factory-reset")

    # Wipe the workbook.
    wb = _open_active_workbook()
    try:
        _clear_sheet_rows(wb["Students"])
        _clear_sheet_rows(wb["Attendance"])
        if "Absences" in wb.sheetnames:
            _clear_sheet_rows(wb["Absences"])
        if "AbsenceEvents" in wb.sheetnames:
            _clear_sheet_rows(wb["AbsenceEvents"])
        database.save_workbook_atomic(wb)
    finally:
        wb.close()

    # Re-seed users.json with just the default admin.
    auth.USERS_PATH.unlink(missing_ok=True)
    auth.load_users()   # triggers _seed_default_admin()

    # Remove all generated QR PNGs.
    qr_dir = getattr(students, "QR_DIR", None)
    if qr_dir and Path(qr_dir).exists():
        for png in Path(qr_dir).glob("*.png"):
            png.unlink(missing_ok=True)

    print("  factory reset complete.")
    print("  login:  admin@school.local / change-me  (change immediately)")
    return 0


# ── user ops ───────────────────────────────────────────────────────────────

def cmd_list_users(_args) -> int:
    rows = auth.list_all_users()
    if not rows:
        print("(no users)")
        return 0
    w = max(len(r.get("email", "") or "") for r in rows)
    for u in rows:
        print(f"  {u.get('id'):20s} {u.get('email','').ljust(w)}  {u.get('role','?'):8s} {u.get('name','')}")
    return 0


def cmd_add_user(args) -> int:
    role = args.role.lower().strip()
    if role not in auth.VALID_ROLES:
        print(f"error: role must be one of {', '.join(auth.VALID_ROLES)}", file=sys.stderr)
        return 2
    try:
        u = auth.add_user(
            email=args.email,
            password=args.password,
            role=role,
            name=args.name or args.email.split("@")[0],
        )
    except auth.AuthError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(json.dumps(u, indent=2))
    return 0


def cmd_reset_pw(args) -> int:
    u = auth.find_by_email(args.email)
    if u is None:
        print(f"error: user {args.email!r} not found", file=sys.stderr)
        return 1
    try:
        auth.set_password(u["id"], args.new_password)
    except auth.AuthError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"  password updated for {args.email}")
    return 0


def cmd_delete_user(args) -> int:
    u = auth.find_by_email(args.email)
    if u is None:
        print(f"error: user {args.email!r} not found", file=sys.stderr)
        return 1
    if not _confirm(f"Delete user {args.email} (role={u.get('role')})?", assume_yes=args.yes):
        print("aborted")
        return 1
    try:
        ok = auth.delete_user(u["id"])
    except auth.AuthError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    print(f"  deleted {args.email}" if ok else "  user not found")
    return 0 if ok else 1


# ── dispatch ───────────────────────────────────────────────────────────────

def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="manage.py")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("backup").set_defaults(fn=cmd_backup)
    sub.add_parser("show-settings").set_defaults(fn=cmd_show_settings)
    sub.add_parser("list-users").set_defaults(fn=cmd_list_users)

    sp = sub.add_parser("set-school",
                        help="Set school name. KEY defaults to SchoolName.")
    sp.add_argument("value", help="The school's display name.")
    sp.add_argument("--key", default="SchoolName",
                    help="Setting key (default: SchoolName).")
    sp.add_argument("--no-backup", action="store_true")
    sp.set_defaults(fn=cmd_set_school)

    sp = sub.add_parser("set-logo",
                        help="Install a logo from a local file (png/jpg/svg/webp).")
    sp.add_argument("file", help="Path to the logo image file.")
    sp.set_defaults(fn=cmd_set_logo)

    sub.add_parser("clear-logo",
                   help="Remove the current logo.").set_defaults(fn=cmd_clear_logo)

    sp = sub.add_parser("set-hero",
                        help="Install a login-page backdrop image (png/jpg/webp, up to 8 MB).")
    sp.add_argument("file", help="Path to the backdrop image file.")
    sp.set_defaults(fn=cmd_set_hero)

    sub.add_parser("clear-hero",
                   help="Remove the current login-page backdrop image.").set_defaults(fn=cmd_clear_hero)

    # ── v3.5 Calendar ──────────────────────────────────────────────────
    sp = sub.add_parser("set-working-days",
                        help="Replace the weekly working-day pattern. "
                             "Comma-separated list, e.g. Mon,Tue,Wed,Thu,Fri")
    sp.add_argument("days", help='Comma-separated weekday names ("Mon,Tue,...").')
    sp.set_defaults(fn=cmd_set_working_days)

    sp = sub.add_parser("add-holiday",
                        help="Mark a date as a holiday (overrides weekly working day).")
    sp.add_argument("date", help="ISO date YYYY-MM-DD.")
    sp.add_argument("--label", default="", help='Optional label, e.g. "Diwali".')
    sp.set_defaults(fn=cmd_add_holiday)

    sp = sub.add_parser("mark-working",
                        help="Mark a date as a working day even if its weekday "
                             "is not in the weekly pattern.")
    sp.add_argument("date", help="ISO date YYYY-MM-DD.")
    sp.add_argument("--label", default="",
                    help='Optional label, e.g. "Make-up class".')
    sp.set_defaults(fn=cmd_mark_working)

    sp = sub.add_parser("clear-calendar-entry",
                        help="Remove the holiday/override entry for a date.")
    sp.add_argument("date", help="ISO date YYYY-MM-DD.")
    sp.set_defaults(fn=cmd_clear_calendar_entry)

    sub.add_parser("list-calendar",
                   help="Show working-days config + every calendar override."
                   ).set_defaults(fn=cmd_list_calendar)

    sp = sub.add_parser("clear-attendance")
    sp.add_argument("--yes", action="store_true")
    sp.add_argument("--no-backup", action="store_true")
    sp.set_defaults(fn=cmd_clear_attendance)

    sp = sub.add_parser("clear-students")
    sp.add_argument("--yes", action="store_true")
    sp.add_argument("--no-backup", action="store_true")
    sp.set_defaults(fn=cmd_clear_students)

    sp = sub.add_parser("delete-student")
    sp.add_argument("student_id")
    sp.add_argument("--yes", action="store_true")
    sp.add_argument("--no-backup", action="store_true")
    sp.set_defaults(fn=cmd_delete_student)

    sp = sub.add_parser("import-students")
    sp.add_argument("file")
    sp.add_argument("--no-backup", action="store_true")
    sp.set_defaults(fn=cmd_import_students)

    sp = sub.add_parser("factory-reset")
    sp.add_argument("--yes", action="store_true")
    sp.add_argument("--no-backup", action="store_true")
    sp.set_defaults(fn=cmd_factory_reset)

    sp = sub.add_parser("add-user")
    sp.add_argument("email")
    sp.add_argument("password")
    sp.add_argument("role")
    sp.add_argument("--name", default="")
    sp.set_defaults(fn=cmd_add_user)

    sp = sub.add_parser("reset-pw")
    sp.add_argument("email")
    sp.add_argument("new_password")
    sp.set_defaults(fn=cmd_reset_pw)

    sp = sub.add_parser("delete-user")
    sp.add_argument("email")
    sp.add_argument("--yes", action="store_true")
    sp.set_defaults(fn=cmd_delete_user)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
