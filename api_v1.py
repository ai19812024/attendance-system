"""
api_v1.py
---------
JSON API blueprint that lets the Next.js v2 frontend talk to the
existing Phase 1-11 Python services. Mounted at /api/v1/*.

Conventions
    * JSON only on the wire. Error responses use the uniform shape:
        {"error": {"code": "<machine_code>", "message": "<human>"}}
    * CSRF: GET /api/v1/csrf bootstraps a token tied to the session
      cookie. State-changing POSTs require X-CSRF-Token (or csrf_token
      in the JSON body) and are constant-time compared.
    * Cookies: the existing Flask session cookie is HttpOnly +
      SameSite=Lax (set by app.create_app). When the Next dev server
      proxies /api/v1/* through to Flask (see next.config.mjs), the
      browser sees a single origin and cookies just work.
    * No new dependencies. Uses Flask's blueprint + jsonify.
    * Year-scoped by construction: every read goes through
      database.get_db_path(), so swapping the active year via
      POST /years/switch flows through to the next request.
"""

from __future__ import annotations

import functools
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import date

from flask import Blueprint, g, jsonify, make_response, request, send_file, session

import io

import absences
import attendance
import auth
import calendar_mod
import database
import idcard
import reports
import students


bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")


# --- Auth decorators -------------------------------------------------------

_SESSION_USER_KEY = "_user_id"


def _current_user():
    """Resolve the logged-in user from session, or None."""
    uid = session.get(_SESSION_USER_KEY)
    if not uid:
        return None
    return auth.find_by_id(uid)


def require_auth(view):
    """Reject 401 if no user is in the session."""
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        user = _current_user()
        if user is None:
            return _error("unauthenticated",
                          "Sign in to continue.", 401)
        g.user = user
        return view(*args, **kwargs)
    return wrapped


def require_role(*roles: str):
    """Allow only listed roles. Implies require_auth."""
    def decorator(view):
        @functools.wraps(view)
        def wrapped(*args, **kwargs):
            user = _current_user()
            if user is None:
                return _error("unauthenticated",
                              "Sign in to continue.", 401)
            if user.get("role") not in roles:
                return _error("forbidden",
                              "You don't have permission for this action.",
                              403)
            g.user = user
            return view(*args, **kwargs)
        return wrapped
    return decorator


# --- Helpers ---------------------------------------------------------------

_CSRF_KEY = "_csrf_token"


def _get_csrf_token() -> str:
    """Same session-storage key as app.get_csrf_token; safe to share."""
    token = session.get(_CSRF_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[_CSRF_KEY] = token
    return token


def _csrf_ok(submitted: str | None) -> bool:
    expected = session.get(_CSRF_KEY)
    if not expected or not submitted:
        return False
    return secrets.compare_digest(expected, submitted)


def _extract_csrf() -> str | None:
    return (
        request.headers.get("X-CSRF-Token")
        or request.form.get("csrf_token")
        or (request.get_json(silent=True) or {}).get("csrf_token")
    )


def _error(code: str, message: str, http: int = 400):
    return jsonify({"error": {"code": code, "message": message}}), http


# --- Public student shape (DOB hidden, Age derived) -----------------------

def _public_student(row: dict) -> dict:
    """Drop DateOfBirth from read responses; add Age. Phase 8 invariant."""
    out = dict(row)
    dob = out.pop("DateOfBirth", None)
    out["Age"] = students.calculate_age(dob)
    return out


# --- Endpoints -------------------------------------------------------------

# --- Bootstrap + auth ------------------------------------------------------

@bp.get("/")
def index():
    """
    Discovery endpoint — lists every URL on the blueprint as JSON.
    Useful so an operator hitting /api/v1/ in the browser gets something
    informative instead of a Flask 404. Cheap to compute on every call.
    """
    from flask import current_app
    routes: list[dict[str, str]] = []
    for r in current_app.url_map.iter_rules():
        if not r.rule.startswith("/api/v1"):
            continue
        if r.rule == "/api/v1/":
            continue
        methods = sorted(m for m in r.methods if m not in ("OPTIONS", "HEAD"))
        routes.append({
            "method": ",".join(methods),
            "path":   r.rule,
        })
    routes.sort(key=lambda x: x["path"])
    return jsonify({
        "name":    "Smart Attendance System API",
        "version": "v1",
        "routes":  routes,
    })


@bp.get("/csrf")
def csrf_bootstrap():
    """SPA bootstrap. No auth required so the login form can use it."""
    return jsonify({"token": _get_csrf_token()})


# --- Rate limiter (v3.0) ---------------------------------------------------
#
# Simple sliding-window limiter to stop credential-stuffing against
# /auth/login. In-process + in-memory; resets on restart. Sufficient for
# a single-Flask-process school deployment (no Redis dep).
#
#   _LOGIN_WINDOW_SEC  — how far back we look (60 s default).
#   _LOGIN_MAX_TRIES   — failed attempts allowed per (ip, email) in that window.

_LOGIN_WINDOW_SEC = 60.0
_LOGIN_MAX_TRIES  = 8
_login_attempts: dict[tuple[str, str], deque[float]] = defaultdict(deque)
_login_lock = threading.Lock()


def _login_throttled(ip: str, email: str) -> tuple[bool, float]:
    """Return (throttled, retry_after_sec)."""
    now = time.monotonic()
    key = (ip, email)
    with _login_lock:
        q = _login_attempts[key]
        # Drop entries older than the window.
        while q and (now - q[0]) > _LOGIN_WINDOW_SEC:
            q.popleft()
        if len(q) >= _LOGIN_MAX_TRIES:
            retry = _LOGIN_WINDOW_SEC - (now - q[0])
            return True, max(retry, 1.0)
        return False, 0.0


def _record_login_failure(ip: str, email: str) -> None:
    with _login_lock:
        _login_attempts[(ip, email)].append(time.monotonic())


def _reset_login_attempts(ip: str, email: str) -> None:
    with _login_lock:
        _login_attempts.pop((ip, email), None)


@bp.post("/auth/login")
def auth_login():
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    payload = request.get_json(silent=True) or {}
    email = (payload.get("email") or "").strip().lower()
    password = payload.get("password") or ""
    if not email or not password:
        return _error("validation_error",
                      "Email and password are required.", 400)

    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr
          or "unknown").split(",")[0].strip()
    throttled, retry_after = _login_throttled(ip, email)
    if throttled:
        resp = _error("rate_limited",
                      f"Too many attempts. Try again in {int(retry_after)}s.",
                      429)
        resp[0].headers["Retry-After"] = str(int(retry_after))
        return resp

    user = auth.find_by_email(email)
    if user is None or not auth.verify_password(password,
                                                user.get("password_hash", "")):
        _record_login_failure(ip, email)
        # Generic message — don't leak which half was wrong.
        return _error("bad_credentials",
                      "Invalid email or password.", 401)
    # Successful login — clear any recorded failures.
    _reset_login_attempts(ip, email)
    # Rotate the session ID-equivalent (Flask uses signed cookies, so
    # we change the CSRF token to invalidate cross-tab pre-login tokens).
    session.pop("_csrf_token", None)
    session[_SESSION_USER_KEY] = user["id"]
    session.permanent = True
    return jsonify({"user": auth.public_user(user)})


@bp.post("/auth/logout")
@require_auth
def auth_logout():
    session.pop(_SESSION_USER_KEY, None)
    session.pop("_csrf_token", None)
    return jsonify({"ok": True})


@bp.get("/auth/me")
def auth_me():
    """200 + user when signed in; 401 with the same envelope otherwise."""
    user = _current_user()
    if user is None:
        return _error("unauthenticated", "Sign in to continue.", 401)
    return jsonify({"user": auth.public_user(user)})


@bp.post("/auth/change-password")
@require_auth
def auth_change_password():
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    payload = request.get_json(silent=True) or {}
    current = payload.get("current") or ""
    new = payload.get("new") or ""
    user = g.user
    if not auth.verify_password(current, user.get("password_hash", "")):
        return _error("bad_credentials",
                      "Current password is incorrect.", 401)
    try:
        auth.set_password(user["id"], new)
    except auth.AuthError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify({"ok": True})


# --- App data --------------------------------------------------------------

@bp.get("/tenant")
@require_auth
def tenant():
    """School + active-year context shown in the sidebar."""
    try:
        settings = database.get_settings()
    except Exception:
        settings = {}
    return jsonify({
        # SchoolName comes from the Excel Settings sheet — operators can
        # change it via the legacy /admin page or `run.ps1 set-school`.
        # Fallback is intentionally generic so screenshots from a fresh
        # install don't ship someone else's brand.
        "name": (settings.get("SchoolName") or "Attendance System"),
        "academicYear": settings.get("AcademicYear") or "",
        "activeFile": database.get_active_year_filename(),
    })


@bp.get("/me")
@require_auth
def me():
    """Legacy convenience — same as /auth/me's `user` key."""
    return jsonify(auth.public_user(g.user))


# --- Settings (v3.4) -------------------------------------------------------
#
# Read-mostly: full Settings sheet returned to the admin UI so the School
# identity card can preload the existing values. Write path delegates to
# database.set_setting, which validates the key allow-list and writes
# atomically. Only admins can mutate.

@bp.get("/settings")
@require_role("admin")
def settings_get():
    try:
        s = database.get_settings()
    except Exception:
        s = {}
    return jsonify({
        "schoolName":    s.get("SchoolName")    or "",
        "schoolAddress": s.get("SchoolAddress") or "",
        "principalName": s.get("PrincipalName") or "",
        "schoolPhone":   s.get("SchoolPhone")   or "",
        "academicYear":  s.get("AcademicYear")  or "",
    })


@bp.patch("/settings")
@require_role("admin")
def settings_patch():
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    data = request.get_json(silent=True) or {}

    # Map the JSON-friendly camelCase the UI sends to the canonical
    # Settings-sheet keys the storage layer recognises.
    field_map = {
        "schoolName":    "SchoolName",
        "schoolAddress": "SchoolAddress",
        "principalName": "PrincipalName",
        "schoolPhone":   "SchoolPhone",
    }
    written: list[str] = []
    for in_key, sheet_key in field_map.items():
        if in_key not in data:
            continue
        val = data[in_key]
        if val is None:
            val = ""
        if not isinstance(val, str):
            return _error("validation_error", f"{in_key!r} must be a string.", 400)
        # Trim defensively — operators paste with trailing whitespace
        # surprisingly often, and the Excel sheet rendering doesn't
        # collapse it.
        val = val.strip()
        if len(val) > 200:
            return _error("validation_error", f"{in_key!r} exceeds 200 characters.", 400)
        try:
            database.set_setting(sheet_key, val)
        except ValueError as exc:
            return _error("validation_error", str(exc), 400)
        written.append(in_key)

    return jsonify({"ok": True, "updated": written})


@bp.get("/years")
@require_role("admin")
def years_list():
    return jsonify({"years": database.list_available_years()})


@bp.post("/years/switch")
@require_role("admin")
def years_switch():
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    payload = request.get_json(silent=True) or {}
    filename = (payload.get("filename") or "").strip()
    try:
        database.set_active_year(filename)
        database.init_db()
        return jsonify({"ok": True, "active": filename})
    except database.YearError as exc:
        return _error("year_invalid", str(exc), 400)
    except Exception:
        return _error("internal", "Could not switch year.", 500)


@bp.get("/students")
@require_role("admin", "teacher")
def students_list():
    rows = students.list_students_with_dob()
    return jsonify({"rows": [_public_student(r) for r in rows]})


@bp.get("/students/<student_id>")
@require_role("admin", "teacher")
def students_get(student_id: str):
    s = students.get_student(student_id)
    if s is None:
        return _error("not_found", f"Student {student_id!r} not found.", 404)
    return jsonify(_public_student(s))


@bp.get("/attendance/today")
@require_role("admin", "teacher")
def attendance_today():
    rows = attendance.list_today_attendance()
    return jsonify({"rows": rows, "date": date.today().isoformat()})


@bp.post("/attendance/scan")
@require_role("admin", "teacher")
def attendance_scan():
    """JSON variant of the existing scan endpoint. Same dedup rules."""
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    payload = request.get_json(silent=True) or {}
    student_id = (payload.get("StudentID")
                  or payload.get("student_id") or "").strip()
    try:
        result = attendance.mark_attendance(student_id)
    except attendance.ScanError as exc:
        return _error("scan_invalid", str(exc), 400)
    except Exception:
        return _error("internal", "Internal error marking attendance.", 500)

    # Status → HTTP mapping. present/duplicate are happy paths.
    # non_working = 422 (request well-formed, but the calendar says no).
    # unknown = 404 (student not in roster).
    if result["status"] in ("present", "duplicate"):
        http = 200
    elif result["status"] == "non_working":
        http = 422
    else:
        http = 404
    return jsonify(result), http


@bp.get("/dashboard")
@require_role("admin", "teacher")
def dashboard():
    """
    Aggregated KPIs + heatmap-friendly bucket data for the
    Dashboard page. Year-scoped automatically because every count
    is derived from the active workbook.
    """
    today_rows = attendance.list_today_attendance()
    statuses: dict[str, int] = {"Present": 0, "Absent": 0, "Late": 0}
    for r in today_rows:
        status = str(r.get("Status") or "").strip()
        statuses[status] = statuses.get(status, 0) + 1

    all_students = students.list_students()
    total = len(all_students)
    present_pct = (statuses["Present"] / total) if total else 0.0
    at_risk = sum(
        1 for s in all_students
        if str(s.get("EnrolledNextYear") or "").strip().lower() not in
        ("yes", "y", "true", "1", "on")
    )

    return jsonify({
        "kpis": {
            "present": {"value": statuses["Present"], "ratio": present_pct},
            "absent":  {"value": statuses["Absent"]},
            "late":    {"value": statuses["Late"]},
            "atRisk":  {"value": at_risk,
                        "hint": "Not flagged for next year"},
        },
        "totalStudents": total,
        "year": database.get_settings().get("AcademicYear") or "",
        "date": date.today().isoformat(),
    })


# --- Branding (v3.3) -------------------------------------------------------
#
# Logo upload + serve. The file lives on disk under <project>/branding/
# (handled by database.save_logo / get_logo_path).
#
#   GET    /api/v1/branding/logo            unauth — login page shows it too
#   POST   /api/v1/branding/logo            admin upload (multipart/form-data)
#   DELETE /api/v1/branding/logo            admin clear

@bp.get("/branding/logo")
def branding_logo_get():
    """Public — even the login page can render the logo before sign-in."""
    p = database.get_logo_path()
    if p is None:
        # IMPORTANT: tell the browser NOT to cache the 404. Without this
        # header, a browser that hit /branding/logo before the operator
        # uploaded a logo will keep returning the cached 404 even after
        # the file lands on disk — making it look like the upload didn't
        # work.
        body, status = _error("not_found", "No logo set.", 404)
        resp = make_response(body, status)
        resp.headers["Cache-Control"] = "no-store"
        return resp
    # send_file infers Content-Type from the extension. We pass a
    # short max-age so a fresh upload propagates within a minute.
    resp = send_file(str(p), conditional=True)
    resp.headers["Cache-Control"] = "public, max-age=60, must-revalidate"
    return resp


@bp.post("/branding/logo")
@require_role("admin")
def branding_logo_post():
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    # Accept either multipart (browser file picker) or a raw byte upload
    # with a hint header so the CLI flow can curl directly.
    upload = request.files.get("file")
    if upload is not None:
        filename = (upload.filename or "").strip()
        if not filename:
            return _error("validation_error", "Filename is required.", 400)
        ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        payload = upload.read()
    else:
        ext = (request.headers.get("X-Logo-Ext") or "").strip().lower()
        if ext and not ext.startswith("."):
            ext = "." + ext
        payload = request.get_data() or b""
        if not ext or not payload:
            return _error("validation_error",
                          "Upload a file form field, or POST raw bytes with "
                          "X-Logo-Ext: png|jpg|svg|webp.",
                          400)

    try:
        saved = database.save_logo(payload, ext)
    except ValueError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify({"ok": True, "filename": saved.name, "size": len(payload)})


@bp.delete("/branding/logo")
@require_role("admin")
def branding_logo_delete():
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    removed = database.clear_logo()
    return jsonify({"ok": True, "removed": removed})


# --- Branding hero (v3.4) --------------------------------------------------
#
# Large photographic backdrop for the login screen left rail. Public GET
# (login is unauthenticated). Admin-only POST / DELETE with CSRF.

@bp.get("/branding/hero")
def branding_hero_get():
    """Public — login page renders it before sign-in."""
    p = database.get_hero_path()
    if p is None:
        # Tell the browser NOT to cache the 404 (see logo handler above
        # for the rationale). Same root cause — a stale cached 404 made
        # freshly uploaded heroes invisible on /login.
        body, status = _error("not_found", "No hero image set.", 404)
        resp = make_response(body, status)
        resp.headers["Cache-Control"] = "no-store"
        return resp
    resp = send_file(str(p), conditional=True)
    # Hero changes rarely; short cache prevents thundering reload but
    # still picks up a swap within a minute.
    resp.headers["Cache-Control"] = "public, max-age=60, must-revalidate"
    return resp


@bp.post("/branding/hero")
@require_role("admin")
def branding_hero_post():
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    upload = request.files.get("file")
    if upload is not None:
        filename = (upload.filename or "").strip()
        if not filename:
            return _error("validation_error", "Filename is required.", 400)
        ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        payload = upload.read()
    else:
        ext = (request.headers.get("X-Hero-Ext") or "").strip().lower()
        if ext and not ext.startswith("."):
            ext = "." + ext
        payload = request.get_data() or b""
        if not ext or not payload:
            return _error("validation_error",
                          "Upload a file form field, or POST raw bytes with "
                          "X-Hero-Ext: png|jpg|webp.",
                          400)

    try:
        saved = database.save_hero(payload, ext)
    except ValueError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify({"ok": True, "filename": saved.name, "size": len(payload)})


@bp.delete("/branding/hero")
@require_role("admin")
def branding_hero_delete():
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    removed = database.clear_hero()
    return jsonify({"ok": True, "removed": removed})


# --- Users (v2.9) ----------------------------------------------------------
#
# Admin-only. Lets a logged-in admin manage the user roster from the
# v2 UI instead of having to drop to the manage.py CLI.

@bp.get("/users")
@require_role("admin")
def users_list():
    return jsonify({"users": auth.list_all_users()})


@bp.post("/users")
@require_role("admin")
def users_create():
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    payload = request.get_json(silent=True) or {}
    email    = str(payload.get("email") or "").strip().lower()
    name     = str(payload.get("name")  or "").strip()
    password = str(payload.get("password") or "")
    role     = str(payload.get("role")  or "").strip().lower()
    if role not in auth.VALID_ROLES:
        return _error("role_invalid",
                      f"Role must be one of {', '.join(auth.VALID_ROLES)}.",
                      400)
    if len(password) < 6:
        return _error("validation_error",
                      "Password must be at least 6 characters.", 400)
    try:
        user = auth.add_user(email=email, name=name or email.split("@")[0],
                             password=password, role=role)
    except auth.AuthError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify({"user": user}), 201


@bp.post("/users/<user_id>/reset-password")
@require_role("admin")
def users_reset_password(user_id: str):
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    payload = request.get_json(silent=True) or {}
    new_pw  = str(payload.get("new_password") or "")
    # Accept either snake_case (legacy) or camelCase (v2 frontend).
    force_change = bool(
        payload.get("force_change_on_next_login")
        or payload.get("forceChangeOnNextLogin")
    )
    target = auth.find_by_id(user_id)
    if target is None:
        return _error("not_found", "User not found.", 404)
    try:
        auth.set_password(
            user_id, new_pw,
            must_change_on_next_login=force_change,
        )
    except auth.AuthError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify({"ok": True, "force_change": force_change})


@bp.delete("/users/<user_id>")
@require_role("admin")
def users_delete(user_id: str):
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    # Prevent an admin from accidentally deleting themselves.
    me = _current_user()
    if me and me.get("id") == user_id:
        return _error("self_delete",
                      "Refusing to delete your own account.", 400)
    target = auth.find_by_id(user_id)
    if target is None:
        return _error("not_found", "User not found.", 404)
    try:
        ok = auth.delete_user(user_id)
    except auth.AuthError as exc:
        return _error("validation_error", str(exc), 400)
    if not ok:
        return _error("not_found", "User not found.", 404)
    return jsonify({"ok": True})


# --- Reports (v2.8) --------------------------------------------------------

@bp.get("/reports/attendance")
@require_role("admin", "teacher")
def reports_attendance():
    """
    Filtered attendance rows for the Reports page. Accepts the same
    query params as the legacy /reports HTML page so we can share the
    parser, but answers JSON:
        ?start=YYYY-MM-DD&end=YYYY-MM-DD&class=10-A&student_id=S001
    Returns capped rows + a summary block.
    """
    try:
        filters = reports.parse_filters(request.args.to_dict(flat=True))
    except ValueError as exc:
        return _error("filter_invalid", str(exc), 400)

    rows, truncated = reports.query_rows(filters)
    return jsonify({
        "rows":       rows,
        "summary":    reports.summarize(rows),
        "truncated":  bool(truncated),
        "classes":    reports.available_classes(),
        "filters": {
            "start":      filters.start.isoformat() if filters.start else None,
            "end":        filters.end.isoformat() if filters.end else None,
            "class":      filters.cls or "",
            "student_id": filters.student_id or "",
            "enrollment": getattr(filters, "enrollment", "") or "",
        },
    })


@bp.get("/reports/birthdays")
@require_role("admin", "teacher")
def reports_birthdays():
    """Students with birthdays in the given month (default: current month)."""
    raw = request.args.get("month", "").strip()
    try:
        month = int(raw) if raw else date.today().month
    except ValueError:
        return _error("month_invalid", "Month must be an integer 1-12.", 400)
    if not 1 <= month <= 12:
        return _error("month_invalid", "Month must be 1-12.", 400)

    rows = students.students_with_birthday_in_month(month)
    # Strip the raw DOB so the wire format matches the rest of the API,
    # which always exposes Age instead.
    safe_rows = []
    for r in rows:
        copy = {k: v for k, v in r.items() if k != "DateOfBirth"}
        copy["Age"] = students.calculate_age(r.get("DateOfBirth"))
        safe_rows.append(copy)

    return jsonify({"month": month, "rows": safe_rows})


# --- Absences (Phase 12 / v2.3) -------------------------------------------

@bp.get("/absences")
@require_role("admin", "teacher")
def absences_list():
    status = (request.args.get("status") or "").strip().lower() or None
    student_id = (request.args.get("student_id") or "").strip() or None
    try:
        rows = absences.list_absences(status=status, student_id=student_id)
    except absences.AbsenceError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify({"rows": rows})


@bp.get("/absences/<absence_id>")
@require_role("admin", "teacher")
def absences_get(absence_id: str):
    case = absences.get_absence(absence_id)
    if case is None:
        return _error("not_found", "Absence case not found.", 404)
    return jsonify(case)


@bp.post("/absences")
@require_role("admin", "teacher")
def absences_create():
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    payload = request.get_json(silent=True) or {}

    # Teachers submit cases as `requested`; admins may pre-approve.
    desired_status = (payload.get("status") or "requested").strip().lower()
    if g.user.get("role") != "admin" and desired_status != "requested":
        return _error("forbidden",
                      "Only admins can create pre-approved cases.", 403)

    try:
        case = absences.create_absence(
            student_id     = payload.get("StudentID") or payload.get("student_id"),
            start_date     = payload.get("start_date") or payload.get("StartDate"),
            end_date       = payload.get("end_date")   or payload.get("EndDate") or "",
            reason_code    = payload.get("reason_code") or payload.get("ReasonCode"),
            reason_text    = payload.get("reason_text") or payload.get("ReasonText") or "",
            actor          = g.user,
            initial_status = desired_status,
        )
    except absences.AbsenceError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify(case), 201


@bp.patch("/absences/<absence_id>")
@require_role("admin", "teacher")
def absences_patch(absence_id: str):
    """Status transitions. Approve / deny are admin-only."""
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    payload = request.get_json(silent=True) or {}
    new_status = (payload.get("status") or "").strip().lower()
    if not new_status:
        return _error("validation_error", "Status is required.", 400)

    if new_status in ("approved", "denied") and g.user.get("role") != "admin":
        return _error("forbidden",
                      "Only admins can approve or deny absences.", 403)

    try:
        case = absences.update_status(
            absence_id = absence_id,
            new_status = new_status,
            actor      = g.user,
            note       = payload.get("note") or "",
        )
    except absences.AbsenceError as exc:
        # Distinguish "not found" from other validation errors.
        code = "not_found" if "not found" in str(exc).lower() else "validation_error"
        http = 404 if code == "not_found" else 400
        return _error(code, str(exc), http)
    return jsonify(case)


@bp.post("/absences/<absence_id>/notes")
@require_role("admin", "teacher")
def absences_add_note(absence_id: str):
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    payload = request.get_json(silent=True) or {}
    try:
        case = absences.add_note(
            absence_id = absence_id,
            actor      = g.user,
            text       = payload.get("text") or "",
        )
    except absences.AbsenceError as exc:
        code = "not_found" if "not found" in str(exc).lower() else "validation_error"
        http = 404 if code == "not_found" else 400
        return _error(code, str(exc), http)
    return jsonify(case), 201


# --- Parent portal (Phase 13 / v2.5) --------------------------------------

def _public_attendance_row(row: dict, *, student_name: str = "") -> dict:
    """Compact, presentation-ready shape for parent timeline rows."""
    out = dict(row)
    out["StudentName"] = student_name or out.get("Name") or ""
    # Date is already an ISO string from attendance.list_attendance_for_students.
    return out


@bp.get("/parent/me")
@require_role("parent")
def parent_me():
    """
    Bundle everything the parent's home screen needs: children list,
    today's attendance per child, recent absence cases.
    Year-scoped — Children are read from the active workbook.
    """
    email = (g.user.get("email") or "").strip()
    children = students.list_students_for_parent(email)
    child_ids = [c["StudentID"] for c in children]

    today_iso = date.today().isoformat()
    today_rows = attendance.list_attendance_for_students(child_ids)
    today_by_student: dict[str, dict] = {}
    for r in today_rows:
        if r.get("Date") == today_iso:
            today_by_student[r["StudentID"]] = r

    children_view: list[dict] = []
    for c in children:
        c_pub = _public_student(c)
        today = today_by_student.get(c_pub["StudentID"])
        children_view.append({
            **c_pub,
            "todayStatus":  today.get("Status") if today else None,
            "todayTime":    today.get("Time") if today else None,
        })

    # Recent open absences relevant to these children.
    open_cases: list[dict] = []
    try:
        for cid in child_ids:
            for case in absences.list_absences(student_id=cid, limit=20):
                if case.get("Status") in ("requested", "approved"):
                    open_cases.append(case)
    except Exception:
        # Absences module already returns "[]" for empty; if a deeper
        # error fires, we still want the home screen to render.
        pass

    return jsonify({
        "children":   children_view,
        "openCases":  open_cases,
        "date":       today_iso,
    })


@bp.get("/parent/history")
@require_role("parent")
def parent_history():
    """Attendance history for the parent's children — last 60 days."""
    email = (g.user.get("email") or "").strip()
    children = students.list_students_for_parent(email)
    child_ids = [c["StudentID"] for c in children]
    if not child_ids:
        return jsonify({"rows": [], "children": []})

    from datetime import timedelta
    since = date.today() - timedelta(days=60)
    rows = attendance.list_attendance_for_students(child_ids, since=since)

    by_id = {c["StudentID"]: c.get("Name", "") for c in children}
    enriched = [
        _public_attendance_row(r, student_name=by_id.get(r["StudentID"], ""))
        for r in rows
    ]
    return jsonify({
        "rows":     enriched,
        "children": [_public_student(c) for c in children],
    })


@bp.post("/parent/leave")
@require_role("parent")
def parent_leave():
    """Submit a leave request — creates an absence in `requested` state."""
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    payload = request.get_json(silent=True) or {}

    email = (g.user.get("email") or "").strip()
    children = students.list_students_for_parent(email)
    allowed_ids = {c["StudentID"] for c in children}

    sid = (payload.get("StudentID") or "").strip()
    if sid not in allowed_ids:
        # Treat as not-found rather than forbidden so we don't leak
        # whether the StudentID actually exists in another parent's
        # roster.
        return _error("not_found",
                      "That student isn't linked to your account.", 404)

    try:
        case = absences.create_absence(
            student_id     = sid,
            start_date     = payload.get("start_date") or "",
            end_date       = payload.get("end_date") or "",
            reason_code    = payload.get("reason_code") or "",
            reason_text    = payload.get("reason_text") or "",
            actor          = g.user,
            initial_status = "requested",
        )
    except absences.AbsenceError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify(case), 201


# --- Calendar (v3.5) -------------------------------------------------------
#
# Per-year working-day rules. Auth required (the schedule isn't sensitive
# but neither is it public). Mutations are admin-only with CSRF.

def _actor_email() -> str:
    """Best-effort current-user email for CreatedBy fields."""
    u = getattr(g, "user", None) or {}
    return str(u.get("email") or "admin").strip()


@bp.get("/calendar")
@require_auth
def calendar_get():
    """Full calendar snapshot: working-days config + every entry."""
    start = request.args.get("start") or None
    end   = request.args.get("end")   or None
    try:
        entries = calendar_mod.list_entries(start=start, end=end)
    except calendar_mod.CalendarError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify({
        "workingDays":   list(calendar_mod.get_working_days()),
        "weekdayLabels": list(calendar_mod.WEEKDAY_LABELS),
        "entries": [
            {
                "date":      r["Date"],
                "kind":      r["Kind"],
                "label":     r["Label"],
                "createdAt": r["CreatedAt"],
                "createdBy": r["CreatedBy"],
            }
            for r in entries
        ],
    })


@bp.get("/calendar/today")
@require_auth
def calendar_today():
    """Compact dashboard widget — today's status + reason."""
    return jsonify(calendar_mod.today_status())


@bp.post("/calendar/holidays")
@require_role("admin")
def calendar_add_holiday():
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    data = request.get_json(silent=True) or {}
    try:
        result = calendar_mod.add_holiday(
            data.get("date"),
            label=str(data.get("label") or ""),
            created_by=_actor_email(),
        )
    except calendar_mod.CalendarError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify(result), 201


@bp.post("/calendar/overrides")
@require_role("admin")
def calendar_add_override():
    """Mark a date as working (overrides weekly non-working weekday)."""
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    data = request.get_json(silent=True) or {}
    try:
        result = calendar_mod.mark_working(
            data.get("date"),
            label=str(data.get("label") or ""),
            created_by=_actor_email(),
        )
    except calendar_mod.CalendarError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify(result), 201


@bp.delete("/calendar/entries/<path:iso_date>")
@require_role("admin")
def calendar_delete_entry(iso_date: str):
    """Remove the calendar entry for a date (holiday OR override)."""
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    try:
        removed = calendar_mod.remove_entry(iso_date)
    except calendar_mod.CalendarError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify({"ok": True, "removed": removed})


@bp.patch("/calendar/working-days")
@require_role("admin")
def calendar_set_working_days():
    """Replace the weekly working-day pattern. Body: { days: [...] }"""
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    data = request.get_json(silent=True) or {}
    days = data.get("days")
    if not isinstance(days, list):
        return _error("validation_error", "Body must include a `days` array.", 400)
    try:
        canonical = calendar_mod.set_working_days(days)
    except calendar_mod.CalendarError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify({"ok": True, "workingDays": list(canonical)})


# ─── ID-card endpoints (v3.7) ──────────────────────────────────────────────
#
# Same surface as the legacy Flask /admin/idcard routes, but JSON for
# status, multipart for upload, raw bytes for the rendered images and
# PDFs. Every write requires admin role + CSRF; reads require any auth
# so teachers can also print cards for their classes.
#
# The PNG/PDF responses stream from a tiny BytesIO and never persist
# the rendered image to disk — keeps temp dirs clean and avoids leaking
# personally-identifying card data outside the running process.


def _iobuf(data: bytes) -> io.BytesIO:
    buf = io.BytesIO(data)
    buf.seek(0)
    return buf


@bp.get("/idcards/templates")
@require_auth
def idcards_templates_get():
    """Per-side template installation status."""
    return jsonify(idcard.template_status())


@bp.post("/idcards/templates")
@require_role("admin")
def idcards_templates_post():
    """Upload a new front/back template. Body: multipart/form-data."""
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    side = (request.form.get("side") or "").strip().lower()
    if side not in idcard.VALID_SIDES:
        return _error(
            "validation_error",
            "Field `side` must be 'front' or 'back'.",
            400,
        )
    upload = request.files.get("file")
    if upload is None or upload.filename == "":
        return _error("validation_error", "No file uploaded.", 400)
    try:
        idcard.save_template(
            side, upload.stream,
            filename_hint=upload.filename or "",
        )
    except idcard.TemplateError as exc:
        return _error("validation_error", str(exc), 400)
    return jsonify({"ok": True, "side": side, "status": idcard.template_status()})


@bp.delete("/idcards/templates/<side>")
@require_role("admin")
def idcards_templates_delete(side: str):
    """Remove an installed template so the admin can re-upload."""
    if not _csrf_ok(_extract_csrf()):
        return _error("csrf_failed", "Security check failed.", 403)
    side = (side or "").strip().lower()
    if side not in idcard.VALID_SIDES:
        return _error(
            "validation_error",
            "Side must be 'front' or 'back'.",
            400,
        )
    path = idcard.template_path(side)
    removed = False
    if path is not None:
        try:
            path.unlink()
            removed = True
        except OSError:
            return _error(
                "filesystem_error",
                f"Could not remove {side} template.",
                500,
            )
    return jsonify({"ok": True, "removed": removed,
                    "status": idcard.template_status()})


def _load_student_or_404(student_id: str):
    student = students.get_student(student_id)
    if student is None:
        return None, _error(
            "not_found",
            f"StudentID {student_id!r} not found.",
            404,
        )
    return student, None


@bp.get("/idcards/<student_id>/front.png")
@require_auth
def idcards_render_front(student_id: str):
    student, err = _load_student_or_404(student_id)
    if err is not None:
        return err
    try:
        data = idcard.render_front_png(student)
    except idcard.CardError as exc:
        return _error("template_missing", str(exc), 409)
    return send_file(
        _iobuf(data),
        mimetype="image/png",
        download_name=f"{student_id}_front.png",
    )


@bp.get("/idcards/<student_id>/back.png")
@require_auth
def idcards_render_back(student_id: str):
    student, err = _load_student_or_404(student_id)
    if err is not None:
        return err
    try:
        data = idcard.render_back_png(student)
    except idcard.CardError as exc:
        return _error("template_missing", str(exc), 409)
    return send_file(
        _iobuf(data),
        mimetype="image/png",
        download_name=f"{student_id}_back.png",
    )


@bp.get("/idcards/<student_id>.pdf")
@require_auth
def idcards_render_pdf(student_id: str):
    student, err = _load_student_or_404(student_id)
    if err is not None:
        return err
    try:
        data = idcard.render_print_pdf(student)
    except idcard.CardError as exc:
        return _error("template_missing", str(exc), 409)
    return send_file(
        _iobuf(data),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"idcard_{student_id}.pdf",
    )
