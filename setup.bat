@echo off
setlocal
set "shell=powershell.exe"
for %%P in (pwsh.exe) do if not "%%~$PATH:P"=="" set "shell=%%~$PATH:P"
"%shell%" -NoProfile -File "%~dp0setup.ps1"
exit /b %ERRORLEVEL%
