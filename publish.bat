@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not "%~1"=="" goto options
python -EB tools\publish.py --apply
set "result=%errorlevel%"
pause
goto done
:options
python -EB tools\publish.py %*
set "result=%errorlevel%"
:done
popd
exit /b %result%
