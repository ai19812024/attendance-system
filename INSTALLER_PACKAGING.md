# Installer Packaging — Build a single `.exe` that installs like Notepad++ / Office

Goal: ship **one** `AttendanceSystem-Setup-X.Y.Z.exe` file that, when double-clicked, behaves exactly like Notepad++ or Microsoft Office Setup:

- Splash screen with EULA accept.
- "Choose install directory" (default `C:\Program Files\AttendanceSystem`).
- Per-user / per-machine option.
- Start-menu shortcuts.
- Optional desktop shortcut.
- Optional "Launch Smart Attendance System now" tick on the final page.
- Registered in Control Panel → Programs and Features (proper uninstaller).
- A signed binary so SmartScreen / Gatekeeper do not warn.
- An auto-update channel that ships X.Y.Z+1 transparently.

This document walks the build pipeline from `npm run build` + `nuitka …` all the way to the signed `Setup.exe`. It also covers the macOS `.dmg` + notarisation and the Linux `.AppImage` path so the same tag triggers all three.

---

## 1. Anatomy of the install

The installed application tree (Windows shown; macOS / Linux are equivalent):

```
C:\Program Files\AttendanceSystem\
├── attendance.exe                ← Tauri / Rust shell with embedded WebView2 (single window)
├── attendance-server.exe         ← Flask backend, Nuitka-built single-file
├── node.exe                      ← Bundled Node 20 runtime (~30 MB)
├── web\                          ← Next.js standalone output
│   ├── server.js
│   ├── .next\standalone\
│   └── .next\static\
├── templates\                    ← Jinja templates (legacy admin)
├── static\                       ← Bootstrap CSS, brand assets
├── branding\                     ← Default logo + hero
├── id_templates\                 ← Sample card templates
├── attendance_core.pyd           ← Rust verifier / fingerprint / key derivation
├── public.key                    ← Embedded Ed25519 public key (signed manifest verifies against this)
├── LICENSE.txt
├── THIRD_PARTY_NOTICES.txt
└── unins000.exe                  ← Inno Setup uninstaller

C:\ProgramData\AttendanceSystem\   ← per-machine data (Excel workbooks, users.json, backups)
%LOCALAPPDATA%\AttendanceSystem\   ← per-user logs, cache
```

The launcher (`attendance.exe`) is what the Start-menu and desktop shortcuts point at. It launches Flask + Node as child processes on `127.0.0.1`, waits for both `/healthz` endpoints to respond, then opens a single WebView2 window pointed at `http://127.0.0.1:3000/`.

---

## 2. Picking the installer toolkit

| Tool | Windows | macOS | Linux | Recommended for this project |
|------|:-------:|:-----:|:-----:|:----------------------------:|
| **Inno Setup** | ✅ | ❌ | ❌ | Yes for Windows |
| **NSIS** | ✅ | ❌ | ❌ | Backup option |
| **WiX (MSI / MSIX)** | ✅ (enterprise) | ❌ | ❌ | Only if customers need Group Policy deployment |
| **`pkgbuild` + `productbuild` → .pkg** | ❌ | ✅ | ❌ | Yes for macOS |
| **DMG + `create-dmg`** | ❌ | ✅ | ❌ | Yes for macOS (more familiar) |
| **AppImage** | ❌ | ❌ | ✅ | Yes for Linux |
| **`.deb` / `.rpm`** | ❌ | ❌ | ✅ | Optional add-on for Debian / Fedora repos |

The matrix the rest of this doc assumes:

- **Windows** — Inno Setup 6 (free, MIT-style permissive license, what Notepad++ itself uses).
- **macOS** — `create-dmg` + `notarytool` (Apple's required notarisation pipeline).
- **Linux** — `appimagetool` (works on every distro, one file).

---

## 3. Windows — Inno Setup pipeline

### 3.1 Why Inno Setup

It is what **Notepad++**, **Audacity**, **WinSCP**, and roughly half of every other small-shop Windows app uses. The script language is Pascal-like and well-documented; the resulting `.exe` is signable; the project is open source and free for commercial use.

### 3.2 Project file

`installer/AttendanceSystem.iss`:

```ini
#define MyAppName        "Smart Attendance System"
#define MyAppPublisher   "[Vendor legal name]"
#define MyAppURL         "https://[your-domain]/"
#define MyAppExeName     "attendance.exe"
#define MyAppVersion     "1.0.0"

[Setup]
AppId={{B7C53C0E-AT-1000-0001-ATTENDANCE-OS}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}support/
AppUpdatesURL={#MyAppURL}updates/
DefaultDirName={autopf}\AttendanceSystem
DefaultGroupName=Smart Attendance System
OutputDir=..\dist
OutputBaseFilename=AttendanceSystem-Setup-{#MyAppVersion}
SetupIconFile=..\branding\app.ico
Compression=lzma2/ultra
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
LicenseFile=..\LICENSE.txt
InfoBeforeFile=..\branding\install-welcome.txt
DisableProgramGroupPage=auto
DisableDirPage=no
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
ArchitecturesInstallIn64BitMode=x64
ArchitecturesAllowed=x64
MinVersion=10.0
CloseApplications=force
RestartIfNeededByRun=no
SignTool=signtool sign /f $f /p $p /t http://timestamp.digicert.com $f
SignedUninstaller=yes

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "french";  MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: desktopicon;
    Description: "{cm:CreateDesktopIcon}";
    GroupDescription: "{cm:AdditionalIcons}";
    Flags: unchecked

Name: startmenu;
    Description: "Create a Start-menu entry";
    GroupDescription: "Shortcuts:";

Name: launchafter;
    Description: "Launch {#MyAppName} after installing";
    GroupDescription: "{cm:AdditionalIcons}"

[Files]
; Single source tree from the dist/ folder produced by `release.ps1`
Source: "..\dist\AttendanceSystem\*"; DestDir: "{app}"; \
    Flags: ignoreversion recursesubdirs createallsubdirs

; ProgramData seed (default config + sample id_templates).
Source: "..\dist\seed\*"; DestDir: "{commonappdata}\AttendanceSystem"; \
    Flags: ignoreversion recursesubdirs onlyifdoesntexist uninsneveruninstall

[Dirs]
Name: "{commonappdata}\AttendanceSystem"; Permissions: users-modify
Name: "{commonappdata}\AttendanceSystem\backups"; Permissions: users-modify
Name: "{localappdata}\AttendanceSystem\logs"; Permissions: users-modify

[Icons]
Name: "{group}\{#MyAppName}";   Filename: "{app}\{#MyAppExeName}"; Tasks: startmenu
Name: "{group}\Uninstall";      Filename: "{uninstallexe}"; Tasks: startmenu
Name: "{commondesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; Required by WebView2 first-run.
Root: HKLM; Subkey: "SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"; \
    Flags: noerror; ValueType: none

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; \
    Flags: nowait postinstall skipifsilent; Tasks: launchafter

[UninstallRun]
; Gracefully stop the running launcher before removing files.
Filename: "{app}\{#MyAppExeName}"; Parameters: "--quit"; Flags: skipifdoesntexist runhidden

[Code]
function InitializeSetup(): Boolean;
begin
  Result := True;
  if not IsWebView2Installed() then begin
    if MsgBox(
      'Microsoft Edge WebView2 runtime is required. Install now?',
      mbConfirmation, MB_YESNO) = IDYES then
        DownloadAndInstallWebView2();
  end;
end;

function IsWebView2Installed(): Boolean;
begin
  Result := RegKeyExists(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}');
end;

procedure DownloadAndInstallWebView2();
var
  ResultCode: Integer;
begin
  // ITP — silent bootstrap download
  Exec(
    ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe'),
    '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;
```

### 3.3 Compile

```powershell
# Inno Setup ships with iscc.exe
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" `
  /Ssigntool="signtool sign /f $f /p $p /t http://timestamp.digicert.com $f" `
  installer\AttendanceSystem.iss
```

Output: `dist\AttendanceSystem-Setup-1.0.0.exe` — **one file**, signed, ~80–120 MB depending on the bundled Node + Python runtimes (10× lighter than Electron).

### 3.4 Per-user vs per-machine

`PrivilegesRequired=lowest` + `PrivilegesRequiredOverridesAllowed=dialog` makes Inno show a prompt at the very start: "Install for me only" (no UAC) or "Install for all users" (UAC consent). This is the exact UX Office uses. Per-user installs live in `%LOCALAPPDATA%\Programs\AttendanceSystem`.

### 3.5 Code signing (required for SmartScreen reputation)

```powershell
signtool sign /sha1 <thumbprint> /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 dist\AttendanceSystem-Setup-1.0.0.exe
```

An **EV Code-Signing certificate** (~$200/yr) gets the SmartScreen warning bypassed immediately. OV certificates build reputation over a few weeks of installs.

---

## 4. macOS — DMG + notarisation

```bash
# 1. Build the .app bundle from Tauri (handled by tauri-action)
npm run tauri build -- --target universal-apple-darwin

# 2. Sign every binary inside the .app
codesign --deep --force --options runtime \
    --sign "Developer ID Application: [Vendor] (<TEAMID>)" \
    "dist/AttendanceSystem.app"

# 3. Wrap in a .dmg with brand polish
create-dmg \
    --volname "Attendance System" \
    --window-pos 200 120 \
    --window-size 600 400 \
    --icon-size 100 \
    --icon "AttendanceSystem.app" 150 200 \
    --app-drop-link 450 200 \
    --background "branding/dmg-background.png" \
    "dist/AttendanceSystem-1.0.0.dmg" "dist/AttendanceSystem.app"

# 4. Notarise (required for macOS 10.15+)
xcrun notarytool submit dist/AttendanceSystem-1.0.0.dmg \
    --apple-id "you@vendor.com" --team-id "<TEAMID>" \
    --keychain-profile "AC_PASSWORD" --wait

# 5. Staple the notarisation ticket onto the DMG
xcrun stapler staple dist/AttendanceSystem-1.0.0.dmg
```

The end user double-clicks the `.dmg`, drags `AttendanceSystem.app` to `Applications`, and the OS treats it as a fully trusted, identified developer build.

---

## 5. Linux — AppImage

```bash
# Build the standalone tree
./scripts/build-linux.sh

# Create an AppDir
mkdir -p AppDir/usr/bin AppDir/usr/share/applications AppDir/usr/share/icons
cp -r dist/* AppDir/usr/bin/
cp branding/attendance.desktop AppDir/usr/share/applications/
cp branding/attendance-256.png AppDir/usr/share/icons/

# Wrap as an .AppImage
appimagetool AppDir dist/AttendanceSystem-1.0.0-x86_64.AppImage

# Sign with minisign for the auto-updater
minisign -Sm dist/AttendanceSystem-1.0.0-x86_64.AppImage
```

The end user just sets `chmod +x` and double-clicks. No package manager involvement. Works on every modern distro.

---

## 6. The full release workflow (GitHub Actions)

```yaml
name: release
on:
  push:
    tags: ['v*']
jobs:
  windows:
    runs-on: windows-2022
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.11' }
      - uses: actions/setup-node@v4
        with: { node-version: '20' }
      - run: pip install -r requirements.txt nuitka maturin
      - run: cd attendance_core && maturin build --release --target x86_64-pc-windows-msvc
      - run: python -m nuitka --standalone --onefile --enable-plugin=anti-bloat
              --windows-icon-from-ico=branding/app.ico
              --include-data-dir=templates=templates
              --include-data-dir=static=static
              app.py -o dist/attendance-server.exe
      - run: cd apps/web && npm ci && npm run build
      - run: cargo build --release   # Rust shell
      - name: Sign binaries (EV cert)
        uses: dlemstra/code-sign-action@v1
        with:
          certificate: ${{ secrets.WIN_CERT_PFX_BASE64 }}
          password:    ${{ secrets.WIN_CERT_PASSWORD }}
          folder:      dist
      - name: Themida (paid tier only)
        if: ${{ secrets.THEMIDA_KEY != '' }}
        run: themida-cli -i dist/attendance-server.exe -o dist/attendance-server.exe -k ${{ secrets.THEMIDA_KEY }}
      - name: Re-sign after Themida
        uses: dlemstra/code-sign-action@v1
        with: { folder: dist }
      - name: Build installer
        run: |
          & "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\AttendanceSystem.iss
      - name: Sign installer
        uses: dlemstra/code-sign-action@v1
        with: { folder: dist }
      - uses: actions/upload-artifact@v4
        with: { name: windows, path: dist/*.exe }

  macos:
    runs-on: macos-14
    # …same idea, ends with codesign + create-dmg + notarytool…

  linux:
    runs-on: ubuntu-22.04
    # …ends with appimagetool + minisign…

  publish:
    needs: [windows, macos, linux]
    runs-on: ubuntu-22.04
    steps:
      - uses: actions/download-artifact@v4
      - name: Push to S3 + update latest.json
        run: ./scripts/publish-release.sh ${{ github.ref_name }}
      - name: Sign latest.json with Ed25519
        run: ./scripts/sign-manifest.sh dist/latest.json
```

The result is a single tag push → three installers + a signed `latest.json` on the CDN. The shipped binary's auto-updater (see `PACKAGING_AND_UPGRADES.md`) consumes that `latest.json` on its next daily check and prompts the operator to upgrade.

---

## 7. Default first-launch behaviour

When the operator double-clicks the Start-menu icon for the first time:

1. `attendance.exe` (the launcher) checks for `license.json` in `%PROGRAMDATA%\AttendanceSystem\`. If missing it shows a one-screen **activation wizard** (license key + "I accept the EULA") and writes the signed license to disk.
2. Launcher starts `attendance-server.exe` (Flask) on `127.0.0.1:5000`.
3. Launcher starts `node web\server.js` on `127.0.0.1:3000`.
4. Polls `GET /healthz` on both ports until they respond.
5. Opens a WebView2 window at `http://127.0.0.1:3000/login`.
6. Adds a system-tray icon with menu: Open, Backup now, Restart server, Show logs, Quit.

Subsequent launches skip step 1 and go straight to step 2.

---

## 8. Uninstall behaviour

- Inno's auto-generated `unins000.exe` removes everything in `C:\Program Files\AttendanceSystem\`.
- It leaves `C:\ProgramData\AttendanceSystem\` (workbooks, users.json, backups) **intact by default** — exactly what Office does, so a re-install does not wipe operator data.
- The final uninstall page offers a tick-box: **"Also delete all my data"**. If ticked, runs `rmdir /s /q "C:\ProgramData\AttendanceSystem"` after confirmation.

---

## 9. Auto-update from this installer to the next

The shipped launcher polls `https://updates.your-domain.com/latest.json` once a day. When `version > installed`:

1. Download the new `AttendanceSystem-Setup-X.Y.Z.exe` to a temp folder.
2. Verify its Ed25519 signature against the embedded public key.
3. Show a "Update available — install now? / later?" toast.
4. On confirm, run `Setup.exe /VERYSILENT /SUPPRESSMSGBOXES /CLOSEAPPLICATIONS /RESTARTAPPLICATIONS` (Inno's standard silent flags) — that replaces all files and restarts the launcher.

Net effect: customers get patches the same way Notepad++ delivers them.

---

## 10. Build artifact size targets

| Artifact | Goal | Notes |
|----------|------|-------|
| Windows installer | < 150 MB | Nuitka + Node20 + WebView2 bootstrap + branding |
| macOS DMG | < 180 MB | Universal binary, both Intel + ARM |
| Linux AppImage | < 140 MB | No Node bundling — uses system bash glue around the standalone Next build |

If totals exceed these, the most impactful trim is downloading the WebView2 bootstrap on first launch instead of bundling it (saves ~100 MB on Windows). The cost is needing the install machine to have internet at first run.

---

## 11. Checklist for the first paid Windows release

- [ ] `iscc.exe` produces a single `Setup.exe` < 150 MB.
- [ ] `signtool verify /pa Setup.exe` returns success.
- [ ] SmartScreen passes immediately on a clean Win 11 VM (EV cert).
- [ ] Installer prompts per-user / per-machine.
- [ ] EULA shown and must be accepted.
- [ ] Start-menu entries created.
- [ ] Optional desktop shortcut.
- [ ] First-launch activation wizard requires a valid license key.
- [ ] System-tray icon visible.
- [ ] `Control Panel → Programs and Features → Uninstall` works.
- [ ] Auto-update tested by tagging X.Y.Z+1 and confirming the toast appears + replace succeeds.
- [ ] Data folder survives uninstall unless the user explicitly opts in to wipe.
