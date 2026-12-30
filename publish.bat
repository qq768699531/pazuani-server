@echo off
rem Double-click publishes to production. Use publish.bat --check for a read-only preview.
rem See tools/publish.py and tools/publish_remote.py for deployment and recovery.
setlocal
pushd "%~dp0" || exit /b 1
if not "%~1"=="" goto options
python -EB -X utf8 tools\publish.py --apply
set "result=%errorlevel%"
pause
goto done
:options
python -EB -X utf8 tools\publish.py %*
set "result=%errorlevel%"
:done
popd
exit /b %result%
