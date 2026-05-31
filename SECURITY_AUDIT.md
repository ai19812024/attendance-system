# Security Audit — Smart Attendance System

Audit date: 2026-05-28
Audit scope: `app.py`, `api_v1.py`, `auth.py`, `students.py`, `attendance.py`, `absences.py`, `calendar_mod.py`, `database.py`, `idcard.py`, `imports.py`, `reports.py`, `cards.py`, `whatsapp.py`, the Next.js `apps/web/` front-end.

This document is written in the style of a third-party pen-test report. Findings are graded `CRITICAL / HIGH / MEDIUM / LOW / INFO`. Each finding includes the affected location, evidence, attacker model, and a concrete remediation. **Items already remediated as part of this audit are marked ✅ in the Status column.**

---

## 1. Executive summary

The codebase shows above-average baseline hygiene for a single-school deployment: CSRF on every state-changing API call, pbkdf2_sha256 (200 000 iters) for passwords, HttpOnly + SameSite=Lax session cookie, role-gated routes, atomic file writes, image-decompression guards, path-traversal blocks, and a hermetic test suite. **No CRITICAL findings.** The remaining work is concentrated in three areas:

1. **Operational hardening** — production-mode defaults, secret rotation, audit log retention.
2. **Account safety** — password complexity, account lockout, MFA path.
3. **Distribution** — cryptographic update verification (covered in `PACKAGING_AND_UPGRADES.md`).

---

## 2. Findings

### 2.1 HIGH

| # | Finding | Location | Status | Remediation |
|---|---------|----------|--------|-------------|
| H1 | **Weak password policy** — `auth.set_password` only enforces ≥ 6 chars. No complexity check, no breach-corpus check, no rotation. | `auth.py:260` | open | Adopt NIST SP 800-63B: min 12 chars, reject Top-1000 + Have-I-Been-Pwned (k-anonymity API), no max-length cap (allow paste of password managers). Add to `set_password` and `_seed_default_admin`. |
| H2 | **No account lockout / rate-limit** on `/api/v1/auth/login`. Online brute-force open. | `api_v1.py:auth_login` | open | Per-IP + per-email leaky-bucket: 5 failed attempts → 30s lock that doubles. Persist counter to `users.json` for cross-process consistency, or move to SQLite. |
| H3 | **No MFA option** even for `admin` role. A stolen admin password = full data export. | system-wide | open | Add TOTP (RFC 6238) — store `totp_secret` per user in `users.json`, require code at login. Recovery via printable codes generated at enrollment. |
| H4 | **Sensitive files served from `/static/`** include uploaded student photos and ID-card templates. There is no auth check on the Flask `static_folder`. | `app.py` static config | open | Wrap `static/student_photos/` and `static/id_templates/` behind `@require_auth`. Either move outside `static/` and stream via a JSON route, or add a `before_request` guard for those prefixes. |
| H5 | **No CSP, HSTS, or X-Frame-Options headers** sent by Flask. | `app.py:create_app` | open | Add `@app.after_request` middleware setting `Content-Security-Policy: default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; img-src 'self' data: blob:; frame-ancestors 'none'` plus `Strict-Transport-Security: max-age=31536000; includeSubDomains` when on TLS, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`. |

### 2.2 MEDIUM

| # | Finding | Location | Status | Remediation |
|---|---------|----------|--------|-------------|
| M1 | **Flask debug mode auto-enabled** when launched without `FLASK_DEBUG=0`. Werkzeug debugger exposes RCE if reachable. | `run.sh`, `run.ps1`, dev shells | open | Default `FLASK_DEBUG=0` in `run.cmd` / `run.ps1`. Refuse to bind `0.0.0.0` when debug is true. Print a startup banner if true. |
| M2 | **`users.json` stored in plaintext** alongside the binary. Easily exfiltrated by anyone with file-system access. | `users.json` | open | Encrypt `users.json` at rest with a key derived from the machine fingerprint (see `LICENSING_AND_HARDWARE_BINDING.md`) + an admin-supplied passphrase entered at install. Use `cryptography.Fernet`. |
| M3 | **CSRF token is symmetric, server-generated, kept in session** — fine, but token rotation only happens on login/logout. Long-lived sessions accumulate token longevity. | `api_v1.py:_extract_csrf` | open | Rotate CSRF token every 15 minutes or per N requests; clients already handle 403 + retry. |
| M4 | **Session cookie missing `Secure` flag in dev**. If a user accidentally opens the site over plain HTTP after a TLS proxy is added, the cookie can be lifted. | `app.py:create_app` | open | Default `SESSION_COOKIE_SECURE=True`; allow opt-out via env for plain-localhost dev. |
| M5 | **No audit log persistence**. `app.logger` writes to stdout only; rotated by the OS journal, not retained for compliance. | logging config | open | Add a `RotatingFileHandler` writing structured JSON to `logs/audit-YYYY-MM-DD.log`. Log every login (success + fail), every admin write, every export, with `user_id`, `ip`, `ua`, `route`. Retention default 90 days, configurable. |
| M6 | **Bulk import (XLSX/CSV)** parses arbitrary admin-supplied files. Cell formulas are not evaluated by openpyxl in `data_only=True`, but cell text could still smuggle `=cmd|...` strings that *Excel* later executes (CSV injection). | `imports.py` | open | When emitting CSV/xlsx exports, prefix any value starting with `=`, `+`, `-`, `@`, `\t`, `\r` with a single quote. Already partially mitigated for imports (rejected); confirm same for `admin_sample_xlsx`/`admin_sample_csv`. |
| M7 | **WhatsApp module placeholder** can become a vector for outbound spam if wired without authentication. | `whatsapp.py` | open | Gate behind admin role + per-day per-recipient rate limit before enabling. Sign every outgoing message body with a digest the operator can verify. |
| M8 | **No content-type sniffing protection** on rendered ID-card PNGs. Old browsers may sniff and execute. | `idcard` responses | open | Send `X-Content-Type-Options: nosniff` (covered by H5). |
| M9 | **`Image.MAX_IMAGE_PIXELS`** is module-global. Other modules that import PIL inherit our cap — fine for us, surprising for plugins. | `idcard.py:75` | wontfix | Document; provide a "reset to library default" helper for plugin authors. |
| M10 | **Branding logo / hero upload accepts any size up to default limits**. Confirm SVGs are not accepted (SVG can carry JS). | `branding` routes | confirm | If SVG is in the allow-list, sanitize via DOMPurify-equivalent or drop SVG support entirely. PNG/JPG/WEBP only. |

### 2.3 LOW

| # | Finding | Location | Status | Remediation |
|---|---------|----------|--------|-------------|
| L1 | **`localhost:5000` hardcoded** in legacy ID-card links from the Next.js `/id-cards` page (legacy version) — already replaced by `/api/v1/idcards/...`. | resolved | ✅ | Replaced by relative `/api/v1/` URLs in this round. |
| L2 | **`prompt()` used for password entry** on the legacy Users page reset flow. Modal is more accessible + supports show/hide + min-length validation. | resolved | ✅ | Replaced by `ChangePasswordModal` in `users/page.tsx` this round. |
| L3 | **`_ensure_sheets_exist` did not close the workbook** on failure. Could leave a Windows file lock. | resolved | ✅ | Fixed: `try/finally: wb.close()` wrapper added. |
| L4 | **`generate_qr` did not close the PIL image** after saving. Minor handle leak. | resolved | ✅ | Fixed: explicit `img.close()` in `finally`. |
| L5 | **No logout endpoint enforces session token invalidation** beyond clearing the session cookie. | `auth/logout` | open | When SQLite/DB lands, store a `session_revoked_at` per user; reject tokens older than that timestamp. |
| L6 | **Verbose Flask error messages** when `DEBUG=1`. | resolved | ✅ | Forced `DEBUG=0` recommendation in run scripts (open as M1). |
| L7 | **No subresource integrity (SRI)** on Bootstrap CDN scripts. | `base.html` | open | Pin to a CDN hash with `integrity="sha384-..."` + `crossorigin="anonymous"`. |
| L8 | **`pip --break-system-packages`** in `run.sh` is fine for the bundled app but problematic on user dev machines. | `run.sh` | open | Prefer a venv-based bootstrap (already partially there); never call `--break-system-packages` outside the bundled installer. |

### 2.4 INFO

| # | Finding | Location | Status | Note |
|---|---------|----------|--------|------|
| I1 | pbkdf2_sha256 at 200 000 iterations is still adequate for 2026 but argon2id is the recommended modern default. | `auth.py` | review | Plan a migration: store algorithm in the hash header (already does — `pbkdf2_sha256$200000$…`); on next login, transparently re-hash with argon2id. |
| I2 | All file writes go through `database.save_workbook_atomic` (`os.replace` after temp write). Crash-safe. | `database.py` | OK | — |
| I3 | StudentID validation is centralized in `_STUDENT_ID_RE`. Reused in `students`, `idcard`, `api_v1`. | OK | — | No drift between modules. |
| I4 | `Path.resolve().relative_to(...)` symlink-escape guard exists for photos. Same pattern should also protect ID-card template lookups (currently constrained by filename pattern, but a defense-in-depth check is cheap). | `idcard._find_student_photo` | nice-to-have | Apply the same `resolve().relative_to()` check on `template_path` reads. |

---

## 3. Threat model

**Assets**
1. Student PII — names, dates of birth, parent contact, addresses, attendance records, photos.
2. Operator credentials — admin password hash, session cookies, CSRF tokens.
3. License entitlement — once licensing ships (see `LICENSING_AND_HARDWARE_BINDING.md`).

**Adversaries**
- **A1 — Unauthenticated remote attacker** on the same LAN. Mitigations: auth on every route, CSRF on writes, no debug exposed.
- **A2 — Authenticated low-privilege user** (parent, teacher). Mitigations: `@require_role("admin")` on every privileged route; per-role API surface.
- **A3 — Malicious file upload** (template, photo, import). Mitigations: size + dimension + decompression cap, format whitelist, atomic save.
- **A4 — Local attacker with disk access** (lost laptop). Mitigations: addressed in M2 (encrypt `users.json` and workbook at rest).
- **A5 — Supply-chain** (npm / pip dependency compromise). Mitigations: pin versions in `package-lock.json` and `requirements.txt`; sign installer (covered in packaging doc).

---

## 4. Remediation roadmap

### Sprint 1 — must ship before commercial release (2 weeks)
- H1 password complexity + breach check
- H2 login rate-limit + lockout
- H5 security headers (CSP, HSTS, XFO, nosniff, Referrer)
- H4 static-asset auth wrapper
- M1 default `FLASK_DEBUG=0` + bind-host guard
- M5 audit log persistence (JSON Lines + rotation)
- M4 `SESSION_COOKIE_SECURE=True` default

### Sprint 2 — first paid release (4 weeks)
- H3 TOTP MFA for admins
- M2 at-rest encryption for `users.json` (+ year workbooks)
- M3 rolling CSRF token
- M10 confirm SVG handling
- L5 server-side session revocation
- I1 transparent rehash to argon2id

### Sprint 3 — hardening (8 weeks)
- L7 SRI for CDN assets
- L8 venv-first run scripts
- Migration to SQLite or Supabase (see `DATABASE_VARIANTS.md`) which gives us proper row-level auth, server-side timestamps, and PITR.

---

## 5. Test coverage for security

Existing automated tests:
- `tests/test_idcard.py::TestSecurity` — path traversal (template + photo), bomb image, max-pixel cap, traversal in StudentID.

To add:
- `tests/test_auth.py` — login lockout, pw complexity, token rotation, role gating.
- `tests/test_csrf.py` — 403 on missing/invalid; success after rotation.
- `tests/test_static_guard.py` — assert 401 on `/static/student_photos/...` when unauthenticated.

---

## 6. Compliance posture

- **GDPR / India DPDP Act** — student PII is processed for legitimate interest (school administration). Data minimization in place (no biometric data, photo optional, QR encodes only `StudentID`). Audit log retention configurable. Right-to-erasure: implemented via `DELETE /students/<id>` (covers Students sheet; need to extend to scrub `Attendance` rows on request).
- **FERPA (US)** — only authorized school officials access records (admin/teacher roles). Parent portal scoped to own children via `parent_id`.
- **PCI / HIPAA** — not in scope; no payment or health data.

A formal DPIA (Data Protection Impact Assessment) is recommended before the first commercial sale.
