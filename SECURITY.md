# Security & Distribution Guide

This document covers two distinct concerns:

1. **Hardening defaults** already baked into the application.
2. **Distribution hardening** — what you do at build/install/operate time to ship the system with high security guarantees.

If you're shipping this to a school, a small office, or any production environment, work through both sections before the first release.

---

## 1. Hardening already in the codebase

| Surface              | Control                                                                                 |
|----------------------|-----------------------------------------------------------------------------------------|
| Password storage     | PBKDF2-HMAC-SHA256, 200 000 iterations, 16-byte random salt per user                    |
| Password compare     | `hmac.compare_digest` — constant-time, defeats timing oracles                           |
| Sessions             | Flask signed cookies, `HttpOnly`, `SameSite=Lax`, rotated on login                      |
| CSRF                 | Per-session token, required on every POST/PATCH/DELETE, constant-time check            |
| Login brute-force    | Sliding-window limiter — 8 failures / 60 s per (IP, email), 429 + `Retry-After`         |
| User deletion guard  | Refuses to delete the last admin or the currently signed-in account                    |
| File uploads         | Bulk-import is bytes-stream, validated row by row, capped (50 k rows, 1 k cards)        |
| QR contents          | StudentID only — never PII, parent phone, address                                       |
| Excel writes         | Atomic `tmp + os.replace`; lock + retry on write contention                             |
| Logs                 | No password hashes, no tokens, no API keys — verified by grep over `server.log`         |
| Default admin        | Auto-seeded **only on first boot** with `must_change_password: true`                    |

The login URL is the only unauthenticated endpoint; everything else returns `401 unauthenticated` until a valid session cookie + correct role is present.

---

## 2. Distribution hardening — build, install, operate

### 2.1 Build the distributable

```powershell
# From the project root on the build machine.
.\build.ps1 -Clean -Version 1.0.0
```

This produces:

- `dist\AttendanceSystem\` — portable tree (run via `run.bat`)
- `dist\setup\AttendanceSystem-Setup-1.0.0.exe` — Inno Setup installer (if Inno Setup 6+ is installed)

Build prerequisites: Python 3.10+, Node 18+, npm. Optionally Inno Setup 6+ for the installer and the Windows SDK for `signtool.exe`.

### 2.2 Code-sign every binary

Unsigned `.exe` files trigger SmartScreen and Defender warnings, and look identical to malware to a careful operator. Sign **before** distribution.

Prerequisites:

- An EV or OV code-signing certificate (DigiCert, SSL.com, Sectigo, etc.).
- The `signtool.exe` from the Windows SDK.
- A timestamp server URL from the cert vendor (or RFC 3161 fallback below).

```powershell
$cert  = "Cert:\CurrentUser\My\<thumbprint>"
$tsa   = "http://timestamp.digicert.com"

signtool sign /sha1 <thumbprint> /fd SHA256 /tr $tsa /td SHA256 `
  dist\AttendanceSystem\attendance-backend.exe
signtool sign /sha1 <thumbprint> /fd SHA256 /tr $tsa /td SHA256 `
  dist\AttendanceSystem\manage.exe
signtool sign /sha1 <thumbprint> /fd SHA256 /tr $tsa /td SHA256 `
  dist\setup\AttendanceSystem-Setup-*.exe
```

Verify:

```powershell
signtool verify /pa /v dist\setup\AttendanceSystem-Setup-1.0.0.exe
Get-AuthenticodeSignature dist\setup\AttendanceSystem-Setup-1.0.0.exe |
  Format-List Status, SignerCertificate, TimeStamperCertificate
```

`Status` must read `Valid`.

### 2.3 Publish a hash next to every download

```powershell
Get-FileHash dist\setup\AttendanceSystem-Setup-1.0.0.exe -Algorithm SHA256
```

Put the resulting hash next to the download link. Operators verify with:

```powershell
Get-FileHash <downloaded>.exe -Algorithm SHA256
```

If the hash doesn't match, the file was tampered with — refuse to install.

### 2.4 Install with least privilege

The supplied `installer/setup.iss` already:

- Installs under `%ProgramFiles%\AttendanceSystem` (admin elevation required, install directory read-only to standard users).
- Creates `%ProgramData%\AttendanceSystem` for data (writable by `Users`, **not** the app binaries).
- Launches the running processes as the current user — not Administrator.
- Adds firewall rules scoped to `remoteip=127.0.0.1` only — no LAN exposure by default.

Do not run the application as Administrator. The Excel workbooks and `users.json` only need user-level write access.

### 2.5 Bind locally; reverse-proxy if you must expose

The frozen `run.bat` binds Flask and Next.js to `127.0.0.1` by default. **Do not** change `ATTENDANCE_HOST` to `0.0.0.0` directly. If you need LAN access:

1. Put a reverse proxy in front (Caddy is easiest, nginx works fine).
2. Terminate TLS at the proxy — never at Flask's dev server.
3. Use a real certificate (Let's Encrypt for public DNS; internal CA for LAN-only).
4. Force HTTPS with `Strict-Transport-Security` for at least 6 months once you've confirmed it works.
5. Add this CSP header on the proxy (no `unsafe-inline`, no `unsafe-eval`):

   ```
   Content-Security-Policy: default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'
   ```

   `style-src 'unsafe-inline'` is required for now by Tailwind's dynamic style injection; everything else is locked down.

6. Add `X-Frame-Options: DENY` and `Referrer-Policy: strict-origin-when-cross-origin`.

Caddy minimum config:

```caddyfile
attendance.example.org {
    encode gzip
    header {
        Strict-Transport-Security "max-age=15768000; includeSubDomains"
        X-Content-Type-Options "nosniff"
        X-Frame-Options "DENY"
        Referrer-Policy "strict-origin-when-cross-origin"
        Content-Security-Policy "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'"
    }
    reverse_proxy 127.0.0.1:3000
}
```

### 2.6 Run as a Windows service (production)

For an always-on deployment, install the two processes as services so they survive reboots and are managed by the OS:

```powershell
# Using NSSM (https://nssm.cc), which wraps any console exe as a service.
nssm install AttendanceBackend  "C:\Program Files\AttendanceSystem\attendance-backend.exe"
nssm set    AttendanceBackend   AppDirectory "C:\ProgramData\AttendanceSystem"
nssm set    AttendanceBackend   AppEnvironmentExtra "ATTENDANCE_HOST=127.0.0.1" "ATTENDANCE_PORT=5000"
nssm set    AttendanceBackend   Start SERVICE_AUTO_START
nssm install AttendanceFrontend "C:\Program Files\nodejs\node.exe" "server.js"
nssm set    AttendanceFrontend  AppDirectory "C:\Program Files\AttendanceSystem\web"
nssm set    AttendanceFrontend  AppEnvironmentExtra "FLASK_ORIGIN=http://127.0.0.1:5000" "PORT=3000"
nssm start  AttendanceBackend
nssm start  AttendanceFrontend
```

Each service runs as `NT AUTHORITY\NetworkService` by default — restrict that account's NTFS rights to `%ProgramData%\AttendanceSystem` only.

### 2.7 Disable the legacy admin pages once v2 covers your workflow

The Bootstrap admin at `/admin` and the legacy reports at `/reports` are still served by Flask for parity. Once every workflow you use is available under the Next.js UI, you can remove them by editing `app.py` to skip registering `@app.route("/admin", ...)` and friends. Smaller surface = fewer XSS sinks.

### 2.8 Operational hygiene

- Change the seeded admin password **on first boot**. The system flags `must_change_password: true` so the operator sees a prompt.
- Take a manual snapshot before every term: `manage.exe backup`.
- Schedule a daily snapshot via Task Scheduler:
  ```powershell
  schtasks /Create /SC DAILY /TN "AttendanceBackup" /ST 22:30 `
    /TR "\"C:\Program Files\AttendanceSystem\manage.exe\" backup" /RL HIGHEST
  ```
- Restrict `users.json` ACL to the service account + Administrators:
  ```powershell
  icacls "C:\ProgramData\AttendanceSystem\users.json" /inheritance:r `
    /grant:r "Administrators:F" "NetworkService:M"
  ```
- Keep dependencies fresh — re-run `.\build.ps1 -Clean` after `pip install -U -r requirements.txt` and `npm update` quarterly. PyInstaller picks up the updated wheels automatically.

### 2.9 Incident-response checklist

If you suspect the workbook or `users.json` was tampered with:

1. Stop both services: `nssm stop AttendanceFrontend; nssm stop AttendanceBackend`.
2. Snapshot the current state: `xcopy /E /I C:\ProgramData\AttendanceSystem .\evidence`.
3. Compare against a known-good backup under `.backups\`.
4. Force-rotate every admin password: `manage.exe reset-pw admin@school.local <new-strong-pw>`.
5. Re-issue every active session by deleting `users.json` and re-creating the operators (drastic; only if compromise is confirmed).

### 2.10 What this system is NOT

- Not a multi-tenant SaaS — Excel files don't survive concurrent writes from multiple processes.
- Not designed for public-internet exposure without a TLS-terminating reverse proxy.
- Not a substitute for an enterprise SSO/IdP. If you need OIDC or SAML, swap `auth.py` and wire to an upstream IdP.

---

## 3. Quick reference

| Task                              | Command                                                      |
|-----------------------------------|--------------------------------------------------------------|
| Build distributable + installer   | `.\build.ps1 -Clean -Version 1.0.0`                          |
| Just the portable tree            | `.\build.ps1 -SkipInstaller`                                 |
| Sign a binary                     | `signtool sign /sha1 <hash> /fd SHA256 /tr <tsa> /td SHA256 <file>` |
| Verify a download                 | `Get-FileHash <file> -Algorithm SHA256`                      |
| Change school branding            | `manage.exe set-school "Your School Name"`                   |
| First-boot password rotation      | `manage.exe reset-pw admin@school.local <new-pw>`            |
| Wipe sample data                  | `manage.exe clear-students --yes`                            |
| Daily backup                      | `manage.exe backup`                                          |
| Factory reset                     | `manage.exe factory-reset --yes`                             |
