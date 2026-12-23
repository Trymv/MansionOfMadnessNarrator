@echo off
setlocal
rem Installs, updates and starts MoM Narrator.
rem
rem The app is copied to %LOCALAPPDATA%\mom-narrator\app, replacing an older copy there, so running
rem this file from a newly downloaded version is all an update takes. Settings live in
rem %APPDATA%\mom-narrator and are never touched. The Python packages go in a short path under
rem %LOCALAPPDATA%, because their deep folders break Windows' 260-character path limit in long paths,
rem and are reinstalled only when requirements.txt changes. A "MoM Narrator" shortcut is put on the desktop.
rem With --install-only the app is not started.

set "INSTALL_ROOT=%LOCALAPPDATA%\mom-narrator"
set "APP_DIR=%INSTALL_ROOT%\app"
set "VENV_DIR=%INSTALL_ROOT%\venv"
set "VENV_PYTHON=%VENV_DIR%\Scripts\python.exe"
set "VENV_PYTHONW=%VENV_DIR%\Scripts\pythonw.exe"
set "INSTALLED_REQUIREMENTS=%VENV_DIR%\requirements.installed.txt"
set "PYTHON_DOWNLOAD_PAGE=https://www.python.org/downloads/release/python-31411/"
set "SOURCE_DIR=%~dp0"
set "SOURCE_DIR=%SOURCE_DIR:~0,-1%"

call :find_python || goto :failed
call :close_running_app
if /i not "%SOURCE_DIR%"=="%APP_DIR%" (
    call :copy_app_files || goto :failed
)
cd /d "%APP_DIR%" || goto :failed

if not exist "%VENV_PYTHONW%" goto :install
if not exist "%INSTALLED_REQUIREMENTS%" goto :install
fc /b requirements.txt "%INSTALLED_REQUIREMENTS%" >nul 2>&1 || goto :install
goto :start

:install
echo Installing what MoM Narrator needs. This takes a few minutes the first time...
if exist "%VENV_DIR%" rmdir /s /q "%VENV_DIR%"
%PYTHON_COMMAND% -m venv "%VENV_DIR%" || goto :failed
"%VENV_PYTHON%" -m pip install --upgrade pip || goto :failed
"%VENV_PYTHON%" -m pip install -r requirements.txt || goto :failed
copy /y requirements.txt "%INSTALLED_REQUIREMENTS%" >nul

:start
call :create_desktop_shortcut
if "%~1"=="--install-only" exit /b 0
echo Starting MoM Narrator. Next time, use the "MoM Narrator" shortcut on your desktop.
start "" /d "%APP_DIR%" "%VENV_PYTHONW%" -m mom_narrator
timeout /t 3 >nul
goto :eof

:copy_app_files
echo Copying MoM Narrator to %APP_DIR% ...
rem /MIR makes the app folder an exact copy, removing files that a newer version no longer has.
robocopy "%SOURCE_DIR%" "%APP_DIR%" /MIR /XD .git .venv venv __pycache__ .pytest_cache voice_samples screenshots build dist bin obj /XF *.pyc *.log /NFL /NDL /NJH /NJS /NP >nul
rem Robocopy exit codes below 8 mean success.
if errorlevel 8 (
    echo Copying the files failed.
    exit /b 1
)
exit /b 0

:close_running_app
rem A running copy keeps its Python files in use, which would block reinstalling the packages.
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$venv = $env:VENV_DIR + '\*';" ^
  "Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like $venv -and $_.CommandLine -like '*mom_narrator*' } |" ^
  "ForEach-Object { Write-Host 'Closing the running MoM Narrator...'; Stop-Process -Id $_.ProcessId -Force }"
exit /b 0

:create_desktop_shortcut
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$desktop = [Environment]::GetFolderPath('Desktop');" ^
  "$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desktop 'MoM Narrator.lnk'));" ^
  "$shortcut.TargetPath = $env:VENV_PYTHONW;" ^
  "$shortcut.Arguments = '-m mom_narrator';" ^
  "$shortcut.WorkingDirectory = $env:APP_DIR;" ^
  "$shortcut.IconLocation = $env:APP_DIR + '\assets\app_icon.ico,0';" ^
  "$shortcut.Description = 'Reads Mansions of Madness text aloud';" ^
  "$shortcut.Save()"
if errorlevel 1 echo Could not create the desktop shortcut. You can start the app by running this file again.
exit /b 0

:find_python
rem onnxruntime does not support Python 3.15 or newer, so an older one is used even when a newer is installed.
set "PYTHON_COMMAND="
set "VERSION_CHECK=import sys; sys.exit(0 if (3, 9) <= sys.version_info[:2] <= (3, 14) else 1)"
for %%V in (3.14 3.13 3.12 3.11 3.10 3.9) do (
    if not defined PYTHON_COMMAND py -%%V -c "%VERSION_CHECK%" >nul 2>&1 && set "PYTHON_COMMAND=py -%%V"
)
if not defined PYTHON_COMMAND (
    python -c "%VERSION_CHECK%" >nul 2>&1 && set "PYTHON_COMMAND=python"
)
if not defined PYTHON_COMMAND (
    echo MoM Narrator needs Python 3.14, or an older one from 3.9 on. Newer versions do not work yet.
    echo Download "Windows installer (64-bit)" at the bottom of this page, and install it:
    echo   %PYTHON_DOWNLOAD_PAGE%
    echo If you have a newer Python, you can keep it: both can be installed at the same time.
    exit /b 1
)
exit /b 0

:failed
echo.
echo Setup failed. The message above says why. Run this file again to retry.
if exist "%INSTALLED_REQUIREMENTS%" del "%INSTALLED_REQUIREMENTS%"
pause
exit /b 1
