@echo off
rem SpecRelay launcher: local copy first, then %RELAY_TOOL% (dir containing relay.py).
set "_relay=%~dp0relay.py"
if not exist "%_relay%" if defined RELAY_TOOL set "_relay=%RELAY_TOOL%\relay.py"
if not exist "%_relay%" (
  echo relay: set RELAY_TOOL to the shared SpecRelay tools\relay directory, or put it on PATH 1>&2
  exit /b 3
)
where py >nul 2>nul
if not errorlevel 1 (
  py -3 "%_relay%" %*
) else (
  python "%_relay%" %*
)
