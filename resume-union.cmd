@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
if not exist ".venv\Scripts\python.exe" (
    powershell.exe -NoProfile -Command "[Console]::WriteLine([regex]::Unescape('\u8bf7\u5148\u6309 README.md \u5b89\u88c5\u4f9d\u8d56'))"
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -B -X utf8 -u "tools\recovery\union_download.py" --download
set "rc=%errorlevel%"
popd
if not "%rc%"=="0" pause
exit /b %rc%
