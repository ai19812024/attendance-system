"""
app.py
------
Smart Attendance System — Flask entry point.

Phase 1: minimal working server.
Phase 2: student management (admin page) + QR generation.

Run locally:
    python app.py
"""

from __future__ import annotations

import logging
import os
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

import attendance
import cards
import database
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
    )

    # Make sure the Excel "database" exists before the first request.
    database.init_db()

    # Expose CSRF token to all templates as `csrf_token`.
    @app.context_processor
    def inject_csrf():
        return {"csrf_token": get_csrf_token()}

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
        return render_template(
            "admin.html",
            students=students.list_students_with_dob(),
            today_iso=date.today().isoformat(),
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
            flash(str(exc), "danger")
        except Exception:
            # Don't leak internal details to the user; log for the admin.
            app.logger.exception("Failed to add student")
            flash("Something went wrong saving the student.", "danger")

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
        )

    @app.route("/reports/birthdays/export.xlsx", methods=["GET"])
    def reports_birthdays_export():
        month = _parse_month(request.args.get("month"), default=date.today().month)
        rows = students.students_with_birthday_in_month(month)
        data = _birthdays_xlsx(rows)
        fname = f"birthdays_{month:02d}.xlsx"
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
        fname = f"birthday_cards_{month:02d}.zip"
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

        provided = (request.headers.get("X-Cron-Token") or
                    request.args.get("token") or "")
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

    # --- WhatsApp Integration -----------------------------------------------

    @app.route("/admin/whatsapp/test", methods=["POST"])
    def whatsapp_test():
        """Test WhatsApp connectivity."""
        if not csrf_ok(request.form.get("csrf_token")):
            return jsonify({
                "status": "error",
                "message": "Security check failed.",
            }), 403

        result = whatsapp.test_connection()
        status_code = 200 if result["status"] == "ok" else 400
        flash(
            f"WhatsApp test: {result.get('message_id', result.get('error'))}",
            "success" if result["status"] == "ok" else "danger",
        )
        return jsonify(result), status_code

    @app.route("/admin/whatsapp/send-birthday", methods=["POST"])
    def whatsapp_send_birthday():
        """Send birthday message for a specific student."""
        if not csrf_ok(request.form.get("csrf_token")):
            return jsonify({
                "status": "error",
                "message": "Security check failed.",
            }), 403

        student_id = (request.form.get("student_id") or "").strip()
        if not student_id:
            return jsonify({
                "status": "error",
                "message": "Student ID required.",
            }), 400

        try:
            student = students.get_student(student_id)
            if not student:
                return jsonify({
                    "status": "error",
                    "message": "Student not found.",
                }), 404

            result = whatsapp.send_birthday_message(
                student.get("Name", "Student"),
                student.get("Class", ""),
            )
            flash(
                f"Birthday message sent for {student['Name']}.",
                "success",
            )
            return jsonify({"status": "ok"}), 200

        except whatsapp.ConfigError as exc:
            flash(f"WhatsApp not configured: {exc}", "danger")
            return jsonify({"status": "error", "message": str(exc)}), 400
        except whatsapp.RateLimitError as exc:
            flash(f"Rate limited: {exc}", "warning")
            return jsonify({"status": "error", "message": str(exc)}), 429
        except Exception as exc:
            app.logger.exception("WhatsApp send failed")
            flash(f"Failed to send: {exc}", "danger")
            return jsonify({"status": "error", "message": str(exc)}), 500

    @app.route("/admin/whatsapp/send-batch", methods=["POST"])
    def whatsapp_send_batch():
        """Send birthday messages to all students with birthdays this month."""
        if not csrf_ok(request.form.get("csrf_token")):
            return jsonify({
                "status": "error",
                "message": "Security check failed.",
            }), 403

        month = date.today().month
        try:
            rows = students.students_with_birthday_in_month(month)
            summary = whatsapp.send_birthdays_batch(rows, send_images=False)

            msg = f"Sent {summary['sent']} messages."
            if summary["failed"]:
                msg += f" {len(summary['failed'])} failed."
            if summary["rate_limited"]:
                msg += " (Rate limited — try again later.)"

            flash(msg, "success" if summary["sent"] > 0 else "warning")
            return jsonify({"status": "ok", "summary": summary}), 200

        except whatsapp.ConfigError as exc:
            flash(f"WhatsApp not configured: {exc}", "danger")
            return jsonify({"status": "error", "message": str(exc)}), 400
        except Exception as exc:
            app.logger.exception("Batch send failed")
            flash(f"Batch send failed: {exc}", "danger")
            return jsonify({"status": "error", "message": str(exc)}), 500

    @app.route("/whatsapp", methods=["GET"])
    def whatsapp_page():
        """WhatsApp integration dashboard."""
        return render_template(
            "reports.html",
            tab="whatsapp",
            classes=reports.available_classes(),
            month=date.today().month,
            month_name=date.today().strftime("%B"),
        )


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
