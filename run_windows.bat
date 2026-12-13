@echo off
rem Starts SHOBS-FLUX with this console window beside it (useful when the program will not start from its icon).
rem Uses the same Python as the shortcuts, and checks the packages first. See setup_python.ps1.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_python.ps1" -AppDir "%~dp0." -Action run
if "%errorlevel%"=="7" goto busy
if errorlevel 1 goto fail
echo.
echo App closed.
pause
exit /b 0
:fail
echo.
echo SHOBS-FLUX did not start, or stopped with an error. Leave this window open and copy the message above.
pause
exit /b 1
:busy
rem SHOBS-P independent review R3-8: another setup window is running; that is not a fault
pause
exit /b 7
