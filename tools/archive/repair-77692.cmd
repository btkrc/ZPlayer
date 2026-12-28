@echo off
setlocal EnableExtensions DisableDelayedExpansion
set "status=1"
pushd "%~dp0..\.." || goto path_error
if not exist "tools/archive/minimal.py" goto script_error
set "python_exe=.venv\Scripts\python.exe"
if exist "%python_exe%" goto run_python
where.exe py.exe >nul 2>&1
if not errorlevel 1 goto run_py
where.exe python.exe >nul 2>&1
if errorlevel 1 goto python_error
set "python_exe=python.exe"

:run_python
"%python_exe%" -X utf8 -u "tools/archive/minimal.py" --repair --download
set "status=%errorlevel%"
goto finish

:run_py
py.exe -3 -X utf8 -u "tools/archive/minimal.py" --repair --download
set "status=%errorlevel%"
goto finish

:python_error
call :message "\u672a\u627e\u5230 Python 3\uff0c\u8bf7\u5b89\u88c5 Python 3.11 \u6216\u66f4\u9ad8\u7248\u672c\u3002"
goto finish

:script_error
call :message "\u542f\u52a8\u5668\u6240\u5728\u76ee\u5f55\u7f3a\u5c11 minimal.py\u3002"

:finish
popd
goto done

:path_error
call :message "\u65e0\u6cd5\u8fdb\u5165\u542f\u52a8\u5668\u6240\u5728\u76ee\u5f55\u3002"

:done
if not "%status%"=="0" call :message "\u4efb\u52a1\u672a\u5b8c\u6210\uff0c\u8bf7\u67e5\u770b\u4e0a\u65b9\u63d0\u793a\u3002\u53ef\u4ee5\u91cd\u65b0\u8fd0\u884c\u7eed\u4f20\u3002"
call :message "\u8bf7\u6309\u4efb\u610f\u952e\u9000\u51fa\u3002"
pause >nul
exit /b %status%

:message
powershell.exe -NoLogo -NoProfile -NonInteractive -Command "if ([Console]::IsOutputRedirected) { [Console]::OutputEncoding = [Text.UTF8Encoding]::new($false) }; [Console]::WriteLine([regex]::Unescape('%~1'))"
exit /b 0
