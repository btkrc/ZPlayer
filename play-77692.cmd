@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "status=1"
set "replay=%~f1"
pushd "%~dp0" || goto path_error
if not exist "tools/recovery/offline.py" goto script_error
set "python_exe=.venv\Scripts\python.exe"
if exist "%python_exe%" goto run_python
where.exe py.exe >nul 2>&1
if not errorlevel 1 goto run_py
where.exe python.exe >nul 2>&1
if errorlevel 1 goto python_error
set "python_exe=python.exe"

:run_python
if defined replay (
    "%python_exe%" -B -X utf8 -u "tools/recovery/offline.py" -- "%replay%"
) else (
    "%python_exe%" -B -X utf8 -u "tools/recovery/offline.py"
)
set "status=%errorlevel%"
goto finish

:run_py
if defined replay (
    py.exe -3 -B -X utf8 -u "tools/recovery/offline.py" -- "%replay%"
) else (
    py.exe -3 -B -X utf8 -u "tools/recovery/offline.py"
)
set "status=%errorlevel%"
goto finish

:python_error
call :message "\u672a\u627e\u5230 Python 3\uff0c\u8bf7\u5b89\u88c5 Python 3.11 \u6216\u66f4\u9ad8\u7248\u672c\u3002"
goto finish

:script_error
call :message "\u542f\u52a8\u5668\u6240\u5728\u76ee\u5f55\u7f3a\u5c11 offline.py\u3002"

:finish
popd
goto done

:path_error
call :message "\u65e0\u6cd5\u8fdb\u5165\u542f\u52a8\u5668\u6240\u5728\u76ee\u5f55\u3002"

:done
if "%status%"=="0" exit /b 0
call :message "\u8bf7\u68c0\u67e5\u6240\u9009\u5f55\u50cf\u4e0e\u5ba2\u6237\u7aef\u7248\u672c\u3002"
call :message "\u8bf7\u6309\u4efb\u610f\u952e\u9000\u51fa\u3002"
pause >nul
exit /b %status%

:message
powershell.exe -NoLogo -NoProfile -NonInteractive -Command "if ([Console]::IsOutputRedirected) { [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false) }; [Console]::WriteLine([regex]::Unescape('%~1'))"
exit /b 0
