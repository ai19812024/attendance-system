# Packaging & Upgrades — How to ship the Smart Attendance System

This document covers turning the current dev tree into a **sellable Windows / macOS / Linux desktop product** with a safe **automatic-update channel** for future releases.

The runtime is two long-running processes:

1. **Flask backend** (Python 3.10+) on `127.0.0.1:5000`.
2. **Next.js frontend** on `127.0.0.1:3000`, proxying `/api/v1/*` to (1).

Both are bundled into a single installer that runs as a Windows service / launchd job / systemd unit and ships a thin native shell that points the user's browser at `http://127.0.0.1:3000`.

---

## 1. Distribution options ranked

| Option | When to pick | Pros | Cons |
|--------|--------------|------|------|
| **A. Tauri shell + bundled `dist/`** ⭐ recommended | You want a real "app" with a single window, system tray, native installer, code-signed updates | Small (~6 MB Rust runtime + payload), proper auto-update, signed installers per OS, no Chromium duplication | Adds Rust to the build chain |
| **B. Electron shell + bundled `dist/`** | Team already knows Electron | Mature, huge ecosystem, well-trodden auto-update (`electron-updater`) | 100+ MB, RAM-heavy, signed-update story is verbose |
| **C. Native browser + service install** (current `run.cmd`) | Internal pilot | Trivial today | No app icon, no tray, user must manage URLs, no auto-update |
| **D. SaaS / private cloud** | Multi-school networks | No per-PC install, central updates, central backups | Bigger compliance surface (see DPIA in `SECURITY_AUDIT.md`); requires the Postgres / Supabase variant (`DATABASE_VARIANTS.md`) |

The build pipeline below assumes **Option A (Tauri)** because it produces signed `.msi` / `.dmg` / `.AppImage` installers and ships a built-in update mechanism that we can pin to our own release server. Substituting Electron is a 1-week swap.

---

## 2. Build pipeline

```
              ┌─────────────────────┐
              │  source repo (git)  │
              └─────────┬───────────┘
                        │  tag vX.Y.Z
                        ▼
           ┌────────────────────────┐
           │  GitHub Actions matrix │
           │   ubuntu, macos, win   │
           └────┬───────────────────┘
                │ for each OS:
                ▼
   ┌─────────────────────────────────────┐
   │ 1. python -m venv .venv             │
   │ 2. pip install -r requirements.txt  │
   │ 3. pyinstaller --onefile app.py     │  → attendance-server[.exe]
   │ 4. cd apps/web && npm ci            │
   │ 5. npm run build (Next standalone)  │  → apps/web/.next/standalone/
   │ 6. Tauri bundles (Rust shell +      │
   │    server + web) into:              │
   │      AttendanceSystem-X.Y.Z.msi     │
   │      AttendanceSystem-X.Y.Z.dmg     │
   │      AttendanceSystem-X.Y.Z.AppImage│
   │ 7. cosign sign + minisign          │
   │ 8. publish to S3 / R2 release dir   │
   │ 9. write `latest.json` manifest     │
   └─────────────────────────────────────┘
```

### 2.1 Python bundling

Use **PyInstaller `--onefile --noconfirm --clean`** with these explicit `--add-data` arguments:

```
templates;templates
static;static
branding;branding
```

Hidden imports to whitelist: `openpyxl.cell._writer`, `PIL._imagingft`, `qrcode.image.pil`, `flask.app`. Test with `pyinstaller --debug imports` and capture import warnings into CI.

### 2.2 Next.js bundling

```
next build               # produces .next/standalone + .next/static
```

Ship `.next/standalone/` (`node server.js` runs against it) plus the static asset tree. The Tauri shell launches `node server.js` as a child process and forwards stdout/stderr to a rotating log file.

### 2.3 Tauri shell duties

- Launch `attendance-server.exe` (Flask) and `node server.js` (Next).
- Wait for both `GET /healthz` and `GET /` to return 200.
- Open the main `WebView2` window at `http://127.0.0.1:3000`.
- System tray: Open, Restart server, Show logs, Quit.
- On Quit: graceful SIGTERM → SIGKILL fallback after 5 s.

### 2.4 Code signing

Required for trustworthy updates and to dodge Windows SmartScreen + macOS Gatekeeper warnings.

| Platform | Signing key | Notes |
|----------|------------|-------|
| Windows | EV Code-Signing Certificate from DigiCert / Sectigo (~$200/yr) | EV gets instant SmartScreen reputation; OV builds reputation over weeks. |
| macOS | Apple Developer ID ($99/yr) + `codesign --options runtime` + notarisation (`notarytool`) | Notarisation is mandatory for macOS 10.15+. |
| Linux | minisign / cosign / GPG (free) | We sign tarballs and `.AppImage`; no OS-level gate. |

Store private keys in a **hardware token** (YubiKey) or in **GitHub Actions OIDC + Cosign keyless**.

---

## 3. Auto-update channel

### 3.1 Manifest format (`latest.json`)

Hosted at a stable URL (`https://updates.your-domain.com/attendance/latest.json`):

```json
{
  "version":   "1.4.0",
  "pub_date":  "2026-09-10T12:00:00Z",
  "notes":     "Markdown-formatted change log",
  "platforms": {
    "windows-x86_64": {
      "url":       "https://.../AttendanceSystem-1.4.0.msi",
      "signature": "base64-minisign-of-the-installer"
    },
    "darwin-aarch64": { … },
    "linux-x86_64":   { … }
  }
}
```

### 3.2 Update flow

1. Shell polls `latest.json` once a day (`If-None-Match` ETag).
2. If `version > current`, download the platform installer to a temp dir.
3. Verify signature with the **embedded** public key (shipped in binary; cannot be rotated by attacker without code-signed update).
4. Present a "Update available — install now / later" dialog with the change log.
5. On confirm: launch the installer, exit current process; installer is responsible for replacing files atomically.

### 3.3 Release channels

- **stable** — default; broad audience.
- **beta** — opt-in via setting; published weekly.
- **dev** — internal; published per merge to `main`.

`latest.json` is published per channel: `latest-stable.json`, `latest-beta.json`, etc.

---

## 4. Per-tenant configuration model

A bundled app must not require an admin to edit `next.config.mjs`. Externalize everything to a single `app.env` file in `%APPDATA%\AttendanceSystem\` / `~/Library/Application Support/AttendanceSystem/` / `~/.config/attendance-system/`:

```ini
ATTENDANCE_PORT=5000
WEB_PORT=3000
ATTENDANCE_DATA_DIR=C:\AttendanceData
LICENSE_KEY=AT-XXXX-XXXX-XXXX
LOG_LEVEL=INFO
```

The shell creates a default `app.env` on first launch and offers an "Open settings folder" tray entry. Operators can rotate `LICENSE_KEY` without reinstalling.

---

## 5. Backup story (operator-facing)

Sellability requires a one-click backup. The Tauri shell exposes a tray entry **"Backup now"** that:

1. Stops the Flask write lock.
2. Copies `attendance_<year>.xlsx`, `users.json`, `static/qrcodes/`, `static/student_photos/`, `static/id_templates/`, `branding/` to `<DATA_DIR>/backups/<YYYY-MM-DD-HHMMSS>.zip`.
3. Releases the lock.
4. Optionally uploads to a configured S3 bucket / OneDrive / Google Drive via the operator's own credentials (rclone-style remote spec).
5. Prunes backups older than N days (default 30, configurable).

Restore is "Settings → Restore from backup …" — picks a zip, validates schema, replaces the data dir, restarts the services.

---

## 6. License files

A signed `license.json` is placed in `<DATA_DIR>/` at install time:

```json
{
  "license_id":    "L-2026-00042",
  "issued_to":     "Greenfield Public School, Bengaluru",
  "seats":         5,
  "valid_from":    "2026-09-01",
  "valid_to":      "2027-08-31",
  "machine_bind":  "<hardware-fingerprint>",
  "signature":     "ed25519:<base64>"
}
```

The Flask backend verifies on every cold start (and once a day in-process). If signature fails or `valid_to` is past, the app boots in **read-only / 7-day grace** mode. Mechanics + hardware binding are documented in `LICENSING_AND_HARDWARE_BINDING.md`.

---

## 7. Telemetry (opt-in)

For sustainability, include **opt-in** anonymous telemetry:

- Crash reports → Sentry self-hosted.
- App-open count, version, OS string. **No** PII, **no** school name unless the operator explicitly opts in to "Share school name for support".

Disabled by default. Surfaced as a one-click toggle in Settings.

---

## 8. CI / CD reference

```yaml
# .github/workflows/release.yml
on:
  push:
    tags: [ 'v*' ]
jobs:
  build:
    strategy:
      matrix:
        os: [ ubuntu-22.04, macos-14, windows-2022 ]
    runs-on: ${{ matrix.os }}
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.11' }
      - uses: actions/setup-node@v4
        with: { node-version: '20' }
      - run: pip install -r requirements.txt pyinstaller
      - run: pyinstaller --onefile --name attendance-server app.py
      - run: cd apps/web && npm ci && npm run build
      - uses: tauri-apps/tauri-action@v0
        with:
          tagName: ${{ github.ref_name }}
          releaseName: ${{ github.ref_name }}
          includeUpdaterJson: true
      - uses: cosign-action@v3   # signs the artifacts
      - uses: aws-actions/s3-upload@v2
        with: { bucket: updates-attendance, prefix: ${{ github.ref_name }} }
```

---

## 9. Checklist before first paid release

- [ ] Code-signing certificates obtained for Windows + macOS.
- [ ] `latest.json` endpoint is HTTPS, behind a CDN with WAF.
- [ ] Public update key is **embedded in the binary** (not fetched).
- [ ] Crash reporter wired and opt-in.
- [ ] One-click backup + restore.
- [ ] License gate enforced (`LICENSING_AND_HARDWARE_BINDING.md`).
- [ ] Privacy / EULA accepted on first launch (`PRIVACY_POLICY.md`, `TERMS_OF_SERVICE.md`, `EULA.md`).
- [ ] Test on Win 10, Win 11, macOS 13/14, Ubuntu 22.04, Debian 12.
- [ ] Help → "Open support session" embeds a signed support log bundle (no PII).
- [ ] Uninstaller leaves `<DATA_DIR>` intact unless the user opts in to "Remove all data".
