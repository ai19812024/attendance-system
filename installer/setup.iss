; setup.iss -- Inno Setup script for the Smart Attendance System
; ---------------------------------------------------------------
; Run from the project root via build.ps1, which invokes:
;   ISCC.exe /DAppVersion=<version> /O<output-dir> installer\setup.iss
;
; Output:
;   AttendanceSystem-Setup-<version>.exe in the -O directory.
;
; Security defaults baked in:
;   * Installs under %ProgramFiles%, requiring admin elevation (so a
;     non-admin app cannot quietly tamper with the binaries).
;   * Data lives under %ProgramData%\AttendanceSystem\ (writable by
;     local users, not by the install directory's binaries).
;   * No "run as administrator" flag on the launchers -- the running
;     server processes get standard-user privileges.
;   * Uninstaller removes binaries only; data is preserved unless the
;     user opts in to wipe it (DataWipe task).
;
; To produce a signed installer, set the SignTool helper in the Inno
; Setup IDE (Tools -> Configure Sign Tools), then add to this file:
;   SignTool=signtool
; SECURITY.md documents the signing flow.

#ifndef AppVersion
#define AppVersion "0.0.0-dev"
#endif

#define AppName        "Smart Attendance System"
#define AppPublisher   "Set Your Organisation"
#define AppExeName     "run.bat"
#define AppId          "{{D1F3B7C8-A4D6-4E8E-90F1-ATTENDANCESYS01}"

[Setup]
AppId={#AppId}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={autopf}\AttendanceSystem
DefaultGroupName=Attendance System
OutputBaseFilename=AttendanceSystem-Setup-{#AppVersion}
Compression=lzma2/ultra
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
DisableProgramGroupPage=auto
DisableDirPage=auto
LicenseFile=
UninstallDisplayName={#AppName}
UninstallDisplayIcon={app}\attendance-backend.exe
; Pin minimum supported OS to Windows 10 1809+ (build 17763) -- earlier
; versions don't ship with the TLS 1.2 defaults we rely on for any
; future outbound integrations.
MinVersion=10.0.17763

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop icon"; \
  GroupDescription: "Additional shortcuts:"; Flags: unchecked
Name: "firewall";    Description: "Open Windows Firewall ports 5000 and 3000 (LOCAL only)"; \
  GroupDescription: "Network:"
; If the user un-ticks "firewall" the app still works on localhost
; because Windows allows loopback by default.

[Files]
; Build output staged by build.ps1.
Source: "..\dist\AttendanceSystem\*"; DestDir: "{app}"; \
  Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
; Per-machine data root (writable by Users group). The launchers
; bind ATTENDANCE_DATA_DIR here so the install directory stays read-only.
Name: "{commonappdata}\AttendanceSystem"; \
  Permissions: users-modify

[Icons]
Name: "{group}\Attendance System";          Filename: "{app}\run.bat"; \
  WorkingDir: "{app}"; IconFilename: "{app}\attendance-backend.exe"
Name: "{group}\Stop Attendance System";     Filename: "{app}\stop.bat"
Name: "{group}\Read Me";                    Filename: "{app}\README.txt"
Name: "{group}\Uninstall";                  Filename: "{uninstallexe}"
Name: "{autodesktop}\Attendance System";    Filename: "{app}\run.bat"; \
  WorkingDir: "{app}"; IconFilename: "{app}\attendance-backend.exe"; \
  Tasks: desktopicon

[Run]
; Add the loopback firewall exceptions (no inbound from LAN).
Filename: "netsh"; \
  Parameters: "advfirewall firewall add rule name=""AttendanceSystem-Backend"" dir=in action=allow protocol=TCP localport=5000 remoteip=127.0.0.1"; \
  Flags: runhidden; Tasks: firewall
Filename: "netsh"; \
  Parameters: "advfirewall firewall add rule name=""AttendanceSystem-Frontend"" dir=in action=allow protocol=TCP localport=3000 remoteip=127.0.0.1"; \
  Flags: runhidden; Tasks: firewall

Filename: "{app}\run.bat"; Description: "Launch now"; \
  Flags: postinstall nowait skipifsilent shellexec

[UninstallRun]
Filename: "{app}\stop.bat"; Flags: runhidden
Filename: "netsh"; Parameters: "advfirewall firewall delete rule name=""AttendanceSystem-Backend"""; \
  Flags: runhidden
Filename: "netsh"; Parameters: "advfirewall firewall delete rule name=""AttendanceSystem-Frontend"""; \
  Flags: runhidden

[UninstallDelete]
Type: filesandordirs; Name: "{app}"
; Intentionally NOT deleting {commonappdata}\AttendanceSystem -- that
; holds the operator's data + backups. See SECURITY.md for the manual
; data-wipe procedure if a clean removal is required.
