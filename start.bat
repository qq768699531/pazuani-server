@echo off
setlocal DisableDelayedExpansion
set "action=serve"
if "%~1"=="" goto run
if /I "%~1"=="serve" goto run
if /I "%~1"=="configure" (
    set "action=configure"
    goto run
)
if /I "%~1"=="check" (
    set "action=check"
    goto run
)
echo Usage: start.bat [configure^|check^|serve] 1>&2
exit /b 2

:run
pushd "%~dp0backend" || exit /b 1
python -E -B -m game %action% --runtime "..\runtime"
set "result=%errorlevel%"
popd
exit /b %result%
