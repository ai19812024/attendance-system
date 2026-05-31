"""
app.py
------
Smart Attendance System — Flask entry point.

Modules wired in (route → module):
    /                    index.html
    /admin               students  (list, add, bulk import, settings)
    /admin/edit/<id>     students.update_student
    /admin/student/<id>  read-only detail page
    /admin/import        imports.import_from_upload
    /admin/sample.xlsx   imports.sample_xlsx_bytes
    /admin/sample.csv    imports.sample_csv_bytes
    /admin/idcard/<id>   idcard (front/back/pdf/print preview)
    /admin/idcard/template      idcard.save_template (side-aware)
    /admin/idcard/settings      idcard.update_school_info
    /attendance          attendance scanner UI
    /attendance/scan     attendance.mark_attendance (JSON, CSRF, Age in
                         payload — DOB stripped, Phase 8)
    /attendance/today    today's attendance JSON
    /reports             reports.parse_filters + query_rows + export
    /reports/birthdays   students.students_with_birthday_in_month
    /reports/whatsapp    whatsapp module (1:1 fan-out, no groups)
    /cron/birthdays/send shared-secret scheduled trigger

Cross-cutting:
    * Per-session CSRF token, constant-time compare.
    * Session cookies HttpOnly + SameSite=Lax.
    * `{{ student | address }}`, `{{ dob | age }}`,
      `{{ dob | age_years }}` Jinja filters reusable in any template.
    * `field_limits` context processor exposes per-field maxlength +
      pattern so HTML stays in sync with the Python validators.

Run locally:
    python app.py
"""

from __future__ import annotations

import logging
import os
import re
import secrets

from datetime import date

from flask import (
    Flask,
    Response,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)

from datetime import timedelta
from typing import Optional

import api_v1
import attendance
import auth
import cards
import database
import idcard
import imports
import reports
import students
import whatsapp
import whatsapp


# --- CSRF helpers -----------------------------------------------------------
# Hand-rolled, per-session CSRF token. We avoid pulling in flask-wtf to
# keep the dependency surface small (CLAUDE.md: "Avoid complex frameworks
# beyond Flask"). The token is regenerated per session and compared with
# secrets.compare_digest to defeat timing attacks.

_CSRF_KEY = "_csrf_token"


def get_csrf_token() -> str:
    """Return the session's CSRF token, creating one on first access."""
    token = session.get(_CSRF_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[_CSRF_KEY] = token
    return token


def csrf_ok(submitted: str | None) -> bool:
    """Constant-time comparison of submitted CSRF token against session."""
    expected = session.get(_CSRF_KEY)
    if not expected or not submitted:
        return False
    return secrets.compare_digest(expected, submitted)


# --- App factory ------------------------------------------------------------

def create_app() -> Flask:
    """Application factory — keeps state out of import time and aids testing."""
    app = Flask(__name__)

    # SECRET_KEY is used by Flask for session cookies (incl. CSRF token
    # storage and flash messages). Prefer an env-supplied key in
    # production; fall back to a strong ephemeral key in dev so we never
    # ship a hard-coded secret.
    app.config["SECRET_KEY"] = os.environ.get(
        "ATTENDANCE_SECRET_KEY",
        secrets.token_hex(32),
    )
    # Cookie hardening — httponly + samesite=Lax give CSRF defense in
    # depth. We don't set Secure because the dev server is plain HTTP;
    # turn it on behind HTTPS in production via env config.
    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(days=7),
    )

    # Make sure the Excel "database" exists before the first request.
    database.init_db()

    # Bootstrap the user store (seeds the default admin on first boot
    # and logs the temporary password as a WARNING so the operator
    # sees it once during startup).
    auth.load_users()

    # JSON API for the v2 Next.js frontend (mounted at /api/v1/*).
    app.register_blueprint(api_v1.bp)

    # Expose CSRF token to all templates as `csrf_token`.
    @app.context_processor
    def inject_csrf():
        return {"csrf_token": get_csrf_token()}

    # `{{ s | address }}` → multi-line postal address (or "" if none).
    # Reusable across admin, edit, detail and ID-card templates so the
    # mailing-label format is defined exactly once.
    @app.template_filter("address")
    def _filter_address(student):
        return students.format_address(student or {})

    # `{{ s.DateOfBirth | age }}` → int years (or None) — for raw use.
    # `{{ s.DateOfBirth | age_years }}` → "12 years" (or "—") — UI string.
    # These derive age dynamically from the stored DOB on every render
    # so the displayed age advances automatically each year with no
    # manual editing required (CLAUDE.md / Phase 8).
    @app.template_filter("age")
    def _filter_age(dob):
        return students.calculate_age(dob)

    @app.template_filter("age_years")
    def _filter_age_years(dob):
        return students.format_age(dob)

    # Expose per-field maxlengths + patterns to every template so HTML
    # never carries magic numbers that can drift from the Python
    # validators. Usage: `maxlength="{{ field_limits.Name.max }}"`.
    @app.context_processor
    def inject_field_limits():
        return {"field_limits": students.FIELD_LIMITS}

    # `{{ s | is_enrolled }}` → bool. Useful in admin table + detail
    # page for badge rendering without exposing the raw string value.
    @app.template_filter("is_enrolled")
    def _filter_is_enrolled(student):
        return students.is_enrolled_next_year(student or {})

    register_routes(app)
    return app


# --- Routes -----------------------------------------------------------------

def register_routes(app: Flask) -> None:
    """Attach routes to the Flask app."""

    @app.route("/")
    def index():
        return render_template(
            "index.html",
            db_path=database.get_db_path().name,
        )

    @app.route("/healthz")
    def healthz():
        # Lightweight liveness check — useful for quick smoke tests.
        return {"status": "ok"}, 200

    @app.route("/admin", methods=["GET"])
    def admin():
        try:
            school_info = idcard.load_config().get("school", {})
        except idcard.ConfigError:
            school_info = {"name": "", "address": ""}

        enrolled_filter = (request.args.get("enrolled") or "all").strip().lower()
        if enrolled_filter not in ("all", "yes", "no"):
            enrolled_filter = "all"

        all_students = students.list_students_with_dob()
        if enrolled_filter == "yes":
            shown = [s for s in all_students
                     if students.is_enrolled_next_year(s)]
        elif enrolled_filter == "no":
            shown = [s for s in all_students
                     if not students.is_enrolled_next_year(s)]
        else:
            shown = all_students

        settings = database.get_settings()
        active_filename = database.get_active_year_filename()

        # Rehydrate any in-flight Add-Student form that failed
        # validation, so the operator doesn't lose what they typed.
        # Pop on read — refreshing the page clears the highlight.
        form_data   = session.pop("admin_add_form", None) or {}
        error_field = session.pop("admin_add_error_field", None)

        return render_template(
            "admin.html",
            students=shown,
            total_count=len(all_students),
            enrolled_count=sum(1 for s in all_students
                               if students.is_enrolled_next_year(s)),
            enrolled_filter=enrolled_filter,
            today_iso=date.today().isoformat(),
            template_status=idcard.template_status(),
            school_info=school_info,
            available_years=database.list_available_years(),
            active_year_filename=active_filename,
            active_year_name=settings.get("AcademicYear") or "",
            carried_forward=settings.get("CarriedForwardCount"),
            year_created_at=settings.get("CreatedAt"),
            form_data=form_data,
            error_field=error_field,
        )

    # --- Attendance scanning -----------------------------------------------

    @app.route("/attendance", methods=["GET"])
    def attendance_page():
        return render_template(
            "attendance.html",
            today=attendance.list_today_attendance(),
        )

    @app.route("/attendance/today", methods=["GET"])
    def attendance_today_json():
        # Read-only listing for the scanner UI to refresh after each scan.
        return jsonify({"rows": attendance.list_today_attendance()})

    @app.route("/attendance/scan", methods=["POST"])
    def attendance_scan():
        """
        JSON endpoint for the scanner.

        Always returns a JSON body shaped like attendance.mark_attendance().
        HTTP status codes:
            200 — present (newly marked)
            200 — duplicate (already marked today)
            404 — unknown StudentID
            400 — malformed input / invalid format
            403 — CSRF check failed
        """
        # Accept token from form field OR X-CSRF-Token header (AJAX-friendly).
        token = (
            request.headers.get("X-CSRF-Token")
            or request.form.get("csrf_token")
            or (request.get_json(silent=True) or {}).get("csrf_token")
        )
        if not csrf_ok(token):
            return jsonify({
                "status": "error",
                "message": "Security check failed. Reload the page.",
            }), 403

        # Accept StudentID from JSON or form payload.
        payload = request.get_json(silent=True) or request.form
        raw_id = payload.get("StudentID") or payload.get("student_id") or ""

        try:
            result = attendance.mark_attendance(raw_id)
        except attendance.ScanError as exc:
            return jsonify({
                "status": "error",
                "message": str(exc),
            }), 400
        except Exception:
            app.logger.exception("attendance_scan failed")
            return jsonify({
                "status": "error",
                "message": "Internal error while marking attendance.",
            }), 500

        http_status = 200 if result["status"] in ("present", "duplicate") else 404
        return jsonify(result), http_status

    # --- Admin -------------------------------------------------------------

    # Field names we accept from the Add Student form. Anything else
    # in the POST (e.g. csrf_token, accidental extras) is dropped on
    # the floor so we don't echo it back into the next page render.
    _ADD_STUDENT_ECHO_FIELDS: tuple[str, ...] = (
        "StudentID", "Name", "Class", "ParentName", "Phone",
        "DateOfBirth", "ParentEmail", "EnrolledNextYear",
        "AddressLine1", "AddressLine2", "ApartmentNumber",
        "City", "State", "ZipCode", "Country",
    )

    def _stash_add_student_form(
        form_mapping, error_field: Optional[str] = None,
    ) -> None:
        """
        Persist the submitted Add-Student values on the session so the
        next /admin GET can rehydrate the form. CSRF tokens are never
        round-tripped — a fresh one is issued on the next render.
        """
        echo = {
            f: (form_mapping.get(f) or "").strip()
            for f in _ADD_STUDENT_ECHO_FIELDS
        }
        session["admin_add_form"] = echo
        if error_field:
            session["admin_add_error_field"] = error_field
        else:
            session.pop("admin_add_error_field", None)

    @app.route("/admin/add", methods=["POST"])
    def admin_add():
        # CSRF check first — reject before touching any storage.
        if not csrf_ok(request.form.get("csrf_token")):
            flash("Security check failed. Please reload and try again.", "danger")
            return redirect(url_for("admin"))

        try:
            cleaned = students.validate_student(request.form)
            students.add_student(cleaned)
            flash(
                f"Student '{cleaned['Name']}' "
                f"({cleaned['StudentID']}) added successfully.",
                "success",
            )
        except students.ValidationError as exc:
            # Re-render the admin page with the values the operator
            # typed so they don't have to start over. The CSRF token is
            # never echoed back — the next page load gets a fresh one.
            _stash_add_student_form(
                request.form,
                error_field=getattr(exc, "field", None),
            )
            flash(str(exc), "danger")
        except Exception:
            # Don't leak internal details to the user; log for the admin.
            app.logger.exception("Failed to add student")
            _stash_add_student_form(request.form, error_field=None)
            flash("Something went wrong saving the student.", "danger")

        return redirect(url_for("admin"))

    # --- Academic year management (Phase 10) ------------------------------

    @app.route("/admin/year/new", methods=["POST"])
    def admin_year_new():
        if not csrf_ok(request.form.get("csrf_token")):
            flash("Security check failed. Please reload and try again.", "danger")
            return redirect(url_for("admin"))
        year_name = (request.form.get("year_name") or "").strip()
        try:
            summary = database.create_year_workbook(year_name)
        except database.YearError as exc:
            flash(f"New academic year rejected: {exc}", "danger")
            return redirect(url_for("admin"))
        except Exception:
            app.logger.exception("create_year_workbook failed")
            flash("Internal error creating the new academic year.", "danger")
            return redirect(url_for("admin"))

        flash(
            f"Academic year {summary['year_name']} started. "
            f"Carried forward {summary['carried_forward']} enrolled student(s). "
            f"Now writing to {summary['filename']}.",
            "success",
        )
        return redirect(url_for("admin"))

    @app.route("/admin/year/switch", methods=["POST"])
    def admin_year_switch():
        if not csrf_ok(request.form.get("csrf_token")):
            flash("Security check failed. Please reload and try again.", "danger")
            return redirect(url_for("admin"))
        filename = (request.form.get("filename") or "").strip()
        try:
            database.set_active_year(filename)
        except database.YearError as exc:
            flash(f"Switch rejected: {exc}", "danger")
            return redirect(url_for("admin"))
        except Exception:
            app.logger.exception("set_active_year failed")
            flash("Internal error switching academic year.", "danger")
            return redirect(url_for("admin"))

        # Make sure the newly-active workbook has all current sheets.
        database.init_db()
        flash(f"Now working in: {filename}", "success")
        return redirect(url_for("admin"))

    # --- Bulk student import ----------------------------------------------

    @app.route("/admin/import", methods=["POST"])
    def admin_import():
        """Upload an .xlsx or .csv file and bulk-insert validated rows."""
        if not csrf_ok(request.form.get("csrf_token")):
            flash("Security check failed. Please reload and try again.", "danger")
            return redirect(url_for("admin"))

        upload = request.files.get("file")
        if not upload or not upload.filename:
            flash("Please choose a file to upload.", "danger")
            return redirect(url_for("admin"))

        try:
            summary = imports.import_from_upload(upload.filename, upload.stream)
        except imports.ImportError_ as exc:
            flash(f"Import failed: {exc}", "danger")
            return redirect(url_for("admin"))
        except Exception:
            app.logger.exception("Import failed")
            flash("Internal error during import.", "danger")
            return redirect(url_for("admin"))

        added = len(summary.get("added", []))
        skipped = len(summary.get("skipped_duplicate", []))
        errors = summary.get("errors", []) + summary.get("parse_errors", [])

        if added:
            flash(f"Imported {added} student(s).", "success")
        if skipped:
            flash(f"Skipped {skipped} duplicate StudentID(s).", "warning")
        if errors:
            preview = "; ".join(
                f"row {e['row']}: {e['message']}" for e in errors[:5]
            )
            extra = "" if len(errors) <= 5 else f" (+{len(errors) - 5} more)"
            flash(f"{len(errors)} row(s) had errors. {preview}{extra}", "danger")

        return redirect(url_for("admin"))

    # --- Edit student -----------------------------------------------------

    @app.route("/admin/edit/<student_id>", methods=["GET"])
    def admin_edit(student_id):
        student = students.get_student(student_id)
        if student is None:
            flash(f"Student '{student_id}' not found.", "danger")
            return redirect(url_for("admin"))
        student["DateOfBirth"] = students.normalize_dob_cell(
            student.get("DateOfBirth")
        )
        return render_template(
            "edit_student.html",
            student=student,
            today_iso=date.today().isoformat(),
        )

    @app.route("/admin/edit/<student_id>", methods=["POST"])
    def admin_edit_save(student_id):
        if not csrf_ok(request.form.get("csrf_token")):
            flash("Security check failed. Please reload and try again.", "danger")
            return redirect(url_for("admin_edit", student_id=student_id))

        # Force-set StudentID to the URL value so a tampered hidden
        # field can't change which row gets rewritten.
        form = dict(request.form)
        form["StudentID"] = student_id

        try:
            cleaned = students.validate_student(form)
            students.update_student(student_id, cleaned)
            flash(
                f"Saved changes for {cleaned['Name']} ({student_id}).",
                "success",
            )
            return redirect(url_for("admin"))
        except students.ValidationError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("admin_edit", student_id=student_id))
        except Exception:
            app.logger.exception("Failed to update student")
            flash("Something went wrong saving the student.", "danger")
            return redirect(url_for("admin_edit", student_id=student_id))

    @app.route("/admin/student/<student_id>", methods=["GET"])
    def admin_student_detail(student_id):
        """Read-only detail / mailing-label view for a single student."""
        student = students.get_student(student_id)
        if student is None:
            flash(f"Student '{student_id}' not found.", "danger")
            return redirect(url_for("admin"))
        student["DateOfBirth"] = students.normalize_dob_cell(
            student.get("DateOfBirth")
        )
        return render_template("student_detail.html", student=student)

    # --- ID card system ---------------------------------------------------

    @app.route("/admin/idcard/template", methods=["POST"])
    def admin_idcard_template_upload():
        if not csrf_ok(request.form.get("csrf_token")):
            flash("Security check failed. Please reload and try again.", "danger")
            return redirect(url_for("admin"))
        side = (request.form.get("side") or "").strip()
        if side not in idcard.VALID_SIDES:
            flash("Please choose which side this template is for.", "danger")
            return redirect(url_for("admin"))
        upload = request.files.get("file")
        if not upload or not upload.filename:
            flash("Please choose a PNG or JPG template to upload.", "danger")
            return redirect(url_for("admin"))
        try:
            saved = idcard.save_template(side, upload.stream,
                                         filename_hint=upload.filename)
            flash(
                f"{side.capitalize()} template installed: {saved.name}",
                "success",
            )
        except idcard.TemplateError as exc:
            flash(f"Upload rejected: {exc}", "danger")
        except Exception:
            app.logger.exception("Template upload failed")
            flash("Internal error during template upload.", "danger")
        return redirect(url_for("admin"))

    @app.route("/admin/idcard/settings", methods=["POST"])
    def admin_idcard_settings():
        if not csrf_ok(request.form.get("csrf_token")):
            flash("Security check failed. Please reload and try again.", "danger")
            return redirect(url_for("admin"))
        try:
            idcard.update_school_info(
                name=request.form.get("school_name", ""),
                address=request.form.get("school_address", ""),
            )
            flash("School info saved.", "success")
        except idcard.ConfigError as exc:
            flash(f"Settings rejected: {exc}", "danger")
        except Exception:
            app.logger.exception("Saving school info failed")
            flash("Internal error saving school info.", "danger")
        return redirect(url_for("admin"))

    @app.route("/admin/idcard/<student_id>/print", methods=["GET"])
    def admin_idcard_print(student_id):
        student = students.get_student(student_id)
        if student is None:
            flash(f"Student '{student_id}' not found.", "danger")
            return redirect(url_for("admin"))
        return render_template(
            "idcard_print.html",
            student=student,
            template_status=idcard.template_status(),
        )

    @app.route("/admin/idcard/<student_id>/front.png", methods=["GET"])
    def admin_idcard_front(student_id):
        student = students.get_student(student_id)
        if student is None:
            return ("Student not found.", 404)
        try:
            data = idcard.render_front_png(student)
        except idcard.CardError as exc:
            return (str(exc), 409)
        return send_file(io_bytes(data), mimetype="image/png",
                         download_name=f"{student_id}_front.png")

    @app.route("/admin/idcard/<student_id>/back.png", methods=["GET"])
    def admin_idcard_back(student_id):
        student = students.get_student(student_id)
        if student is None:
            return ("Student not found.", 404)
        try:
            data = idcard.render_back_png(student)
        except idcard.CardError as exc:
            return (str(exc), 409)
        return send_file(io_bytes(data), mimetype="image/png",
                         download_name=f"{student_id}_back.png")

    @app.route("/admin/idcard/<student_id>.pdf", methods=["GET"])
    def admin_idcard_pdf(student_id):
        student = students.get_student(student_id)
        if student is None:
            return ("Student not found.", 404)
        try:
            data = idcard.render_print_pdf(student)
        except idcard.CardError as exc:
            return (str(exc), 409)
        return send_file(io_bytes(data), mimetype="application/pdf",
                         as_attachment=True,
                         download_name=f"idcard_{student_id}.pdf")

    @app.route("/admin/sample.xlsx", methods=["GET"])
    def admin_sample_xlsx():
        data = imports.sample_xlsx_bytes()
        return send_file(
            io_bytes(data),
            mimetype=("application/vnd.openxmlformats-officedocument."
                      "spreadsheetml.sheet"),
            as_attachment=True,
            download_name="students_sample.xlsx",
        )

    @app.route("/admin/sample.csv", methods=["GET"])
    def admin_sample_csv():
        data = imports.sample_csv_bytes()
        return send_file(
            io_bytes(data),
            mimetype="text/csv; charset=utf-8",
            as_attachment=True,
            download_name="students_sample.csv",
        )

    # --- Reports -----------------------------------------------------------

    @app.route("/reports", methods=["GET"])
    def reports_page():
        try:
            filters = reports.parse_filters(request.args)
        except reports.ReportError as exc:
            flash(str(exc), "danger")
            filters = reports.parse_filters({})

        rows, truncated = reports.query_rows(filters)
        return render_template(
            "reports.html",
            tab="attendance",
            filters=filters,
            classes=reports.available_classes(),
            rows=rows,
            truncated=truncated,
            summary=reports.summarize(rows),
            max_html_rows=reports.MAX_HTML_ROWS,
            active_year_name=_active_year_name(),
            active_year_filename=database.get_active_year_filename(),
        )

    @app.route("/reports/export.xlsx", methods=["GET"])
    def reports_export():
        try:
            filters = reports.parse_filters(request.args)
        except reports.ReportError as exc:
            flash(str(exc), "danger")
            return redirect(url_for("reports_page"))

        data, fname = reports.export_xlsx_bytes(filters)
        return send_file(
            io_bytes(data),
            mimetype=("application/vnd.openxmlformats-officedocument."
                      "spreadsheetml.sheet"),
            as_attachment=True,
            download_name=fname,
        )

    @app.route("/reports/birthdays", methods=["GET"])
    def reports_birthdays():
        month = _parse_month(request.args.get("month"), default=date.today().month)
        try:
            rows = students.students_with_birthday_in_month(month)
        except students.ValidationError as exc:
            flash(str(exc), "danger")
            rows = []
        return render_template(
            "reports.html",
            tab="birthdays",
            classes=reports.available_classes(),
            month=month,
            month_name=date(2000, month, 1).strftime("%B"),
            rows=rows,
            today_iso=date.today().isoformat(),
            active_year_name=_active_year_name(),
            active_year_filename=database.get_active_year_filename(),
        )

    @app.route("/reports/birthdays/export.xlsx", methods=["GET"])
    def reports_birthdays_export():
        month = _parse_month(request.args.get("month"), default=date.today().month)
        rows = students.students_with_birthday_in_month(month)
        data = _birthdays_xlsx(rows)
        fname = f"{_year_prefix_for_download()}birthdays_{month:02d}.xlsx"
        return send_file(
            io_bytes(data),
            mimetype=("application/vnd.openxmlformats-officedocument."
                      "spreadsheetml.sheet"),
            as_attachment=True,
            download_name=fname,
        )

    @app.route("/reports/birthdays/cards.zip", methods=["GET"])
    def reports_birthdays_cards():
        month = _parse_month(request.args.get("month"), default=date.today().month)
        rows = students.students_with_birthday_in_month(month)
        data = cards.render_cards_zip(rows)
        fname = f"{_year_prefix_for_download()}birthday_cards_{month:02d}.zip"
        return send_file(
            io_bytes(data),
            mimetype="application/zip",
            as_attachment=True,
            download_name=fname,
        )

    # --- WhatsApp ----------------------------------------------------------

    @app.route("/reports/whatsapp", methods=["GET"])
    def whatsapp_page():
        month = _parse_month(request.args.get("month"), default=date.today().month)
        recipients = students.students_with_birthday_in_month(month)
        return render_template(
            "reports.html",
            tab="whatsapp",
            month=month,
            month_name=date(2000, month, 1).strftime("%B"),
            wa_config=whatsapp.public_config_view(),
            recipient_count=len(recipients),
            last_send=session.get("_wa_last_send"),
            active_year_name=_active_year_name(),
            active_year_filename=database.get_active_year_filename(),
        )

    @app.route("/reports/whatsapp/test", methods=["POST"])
    def whatsapp_test():
        if not csrf_ok(request.form.get("csrf_token")):
            flash("Security check failed. Please reload.", "danger")
            return redirect(url_for("whatsapp_page"))
        result = whatsapp.test_connection()
        if result["ok"]:
            details = result.get("details") or {}
            flash(
                f"WhatsApp OK · {details.get('verified_name') or 'unverified'} "
                f"({details.get('display_phone_number') or '?'})",
                "success",
            )
        else:
            flash(f"WhatsApp test failed: {result['message']}", "danger")
        return redirect(url_for("whatsapp_page"))

    @app.route("/reports/whatsapp/send", methods=["POST"])
    def whatsapp_send_batch():
        if not csrf_ok(request.form.get("csrf_token")):
            flash("Security check failed. Please reload.", "danger")
            return redirect(url_for("whatsapp_page"))

        month = _parse_month(request.form.get("month"),
                             default=date.today().month)
        rows = students.students_with_birthday_in_month(month)

        try:
            summary = whatsapp.send_birthdays_to_parents_batch(rows)
        except Exception:
            app.logger.exception("WhatsApp batch send failed")
            flash("Internal error during WhatsApp send.", "danger")
            return redirect(url_for("whatsapp_page", month=month))

        if not summary.get("configured", True):
            flash(summary.get("error", "WhatsApp not configured."), "danger")
            return redirect(url_for("whatsapp_page", month=month))

        # Stash a small summary in the session for the next page render.
        session["_wa_last_send"] = {
            "month": month,
            "sent": summary["sent"],
            "failed": summary["failed"],
            "skipped_invalid_phone": summary["skipped_invalid_phone"],
            "rate_limited": summary["rate_limited"],
            # results are masked already
            "results": summary["results"][:200],
        }

        category = "success" if summary["failed"] == 0 else "warning"
        flash(
            f"WhatsApp send complete: {summary['sent']} sent, "
            f"{summary['failed']} failed, "
            f"{summary['skipped_invalid_phone']} skipped (invalid phone).",
            category,
        )
        return redirect(url_for("whatsapp_page", month=month))

    # --- Cron endpoint (for monthly auto-send via OS scheduler) -----------

    @app.route("/cron/birthdays/send", methods=["GET", "POST"])
    def cron_birthdays_send():
        """
        Hit by an external scheduler (Linux cron / Windows Task Scheduler)
        on the 1st of each month. Authenticated by a shared secret read
        from the WHATSAPP_CRON_SECRET env var.
        """
        expected = os.environ.get("WHATSAPP_CRON_SECRET", "").strip()
        if not expected:
            return jsonify({"ok": False,
                            "error": "WHATSAPP_CRON_SECRET not set."}), 503

        # Header-only on purpose: query strings get logged in access
        # logs (werkzeug's default), which would leak the secret. Force
        # callers to use the X-Cron-Token header.
        provided = request.headers.get("X-Cron-Token", "")
        if not provided or not secrets.compare_digest(expected, provided):
            return jsonify({"ok": False, "error": "Unauthorized."}), 401

        month = _parse_month(request.args.get("month"),
                             default=date.today().month)
        rows = students.students_with_birthday_in_month(month)
        try:
            summary = whatsapp.send_birthdays_to_parents_batch(rows)
        except Exception:
            app.logger.exception("cron_birthdays_send failed")
            return jsonify({"ok": False,
                            "error": "Internal error."}), 500

        return jsonify({
            "ok": True,
            "month": month,
            "sent": summary["sent"],
            "failed": summary["failed"],
            "skipped_invalid_phone": summary["skipped_invalid_phone"],
            "rate_limited": summary["rate_limited"],
        }), 200

# --- Local helpers (top-level so they can be unit-tested if needed) --------

def io_bytes(data: bytes):
    """Wrap raw bytes in a BytesIO that send_file can consume."""
    import io
    buf = io.BytesIO(data)
    buf.seek(0)
    return buf


def _parse_month(raw, *, default: int) -> int:
    """Validate ?month=NN. Falls back to `default` on bad/blank input."""
    if not raw:
        return default
    try:
        m = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    if not (1 <= m <= 12):
        return default
    return m


_FILENAME_SAFE_RE = re.compile(r"[^A-Za-z0-9_\-]+")


def _active_year_name() -> str:
    """The active workbook's AcademicYear setting (or '')."""
    try:
        return (database.get_settings().get("AcademicYear") or "").strip()
    except Exception:
        return ""


def _year_prefix_for_download() -> str:
    """Return 'YYYY-YYYY_' for the active academic year, or ''."""
    try:
        year = (database.get_settings().get("AcademicYear") or "").strip()
    except Exception:
        return ""
    if not year:
        return ""
    clean = _FILENAME_SAFE_RE.sub("", year)
    return f"{clean}_" if clean else ""


def _birthdays_xlsx(rows: list[dict]) -> bytes:
    """Tiny inline xlsx exporter for the birthdays report."""
    import io as _io
    from openpyxl import Workbook as _Workbook
    wb = _Workbook(write_only=True)
    try:
        ws = wb.create_sheet(title="Birthdays")
        ws.append(["StudentID", "Name", "Class", "ParentName",
                   "Phone", "DateOfBirth"])
        for r in rows:
            ws.append([
                r.get("StudentID", ""),
                r.get("Name", ""),
                r.get("Class", ""),
                r.get("ParentName", ""),
                r.get("Phone", ""),
                r.get("DateOfBirth", ""),
            ])
        buf = _io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    finally:
        wb.close()


# Top-level instance so `flask run` and `python app.py` both work.
app = create_app()


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
    )
    logging.info("Database file: %s", database.get_db_path())
    logging.info("QR codes: %s", students.QR_DIR)
    logging.info("Attendance module ready: %s", attendance.__name__)

    host = os.environ.get("ATTENDANCE_HOST", "127.0.0.1")
    port = int(os.environ.get("ATTENDANCE_PORT", "5000"))
    debug = os.environ.get("ATTENDANCE_DEBUG", "1") == "1"

    app.run(host=host, port=port, debug=debug)
