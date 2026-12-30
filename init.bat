@echo off
rem Run start.bat configure first. Existing databases are verified without reseeding.
setlocal DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "PYTHONPATH=src;."
python -B -X utf8 -m tools.rds initialize --runtime runtime
set "result=%errorlevel%"
popd
exit /b %result%
