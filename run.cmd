@echo off
REM run.cmd — Windows double-click entrypoint for the attendance system.
REM Sets PowerShell ExecutionPolicy bypass for this invocation only and
REM forwards any args (all|backend|frontend|stop|health) to run.ps1.

setlocal
set "HERE=%~dp0"
powershell -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%HERE%run.ps1" %*
set "RC=%ERRORLEVEL%"
endlocal & exit /b %RC%
