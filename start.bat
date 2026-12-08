@echo off
::| Time Tracker - Windows launcher (same stages and messages as start.sh)
::| -------------------------------------------------------------------------
::| Usage:
::|   start.bat                  set everything up (first run) and start the app
::|   start.bat KEY=VALUE        override a setting for this run (write "KEY=VALUE" in quotes in PowerShell)
::|   start.bat --check          run every setup step, then stop WITHOUT starting the app
::|   start.bat --no-browser     do not open the browser
::|   start.bat --reset-venv     delete the virtual environment and rebuild it
::|   start.bat --no-update      do not look for a GitHub update on this start
::|
::| Settings (as KEY=VALUE arguments or environment variables):
::|   TT_PORT            port to listen on                                (default: 8432)
::|   TT_DB_PATH         full path to the SQLite file                     (default: data\database\timetracker.db)
::|   TT_IDLE_MINUTES    stop the timer after this many minutes without keyboard/mouse input (default: 5, 0 = off)
::|   TT_PYTHON          use this Python interpreter                      (default: first 3.10+ found)
::|   TT_VENV            use another virtual-environment folder           (default: runtime\venv)
::|   TT_OFFLINE         1 = never touch the network (skip pip and the update check)   (default: 0)
::|   TT_AUTO_UPDATE     0 = never update on start (the check in Settings still works)  (default: 1)
::|   TT_GITHUB_REPO     owner/repo to update from (default: the git origin remote, else Settings)
::|   TT_GITHUB_TOKEN    token with read access, only for a private repository
::| -------------------------------------------------------------------------
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul

REM Double-clicked (not started from a console)? Then keep the window open when something goes wrong.
set "DBLCLICK=0"
echo %cmdcmdline% | find /i "%~nx0" >nul && set "DBLCLICK=1"

cd /d "%~dp0"
set "ROOT_DIR=%CD%"

REM -- Per-app constants ------------------------------------------------------
set "APP_NAME=Time Tracker"
set "DEFAULT_PORT=8432"
set "LOG_PREFIX=[TIME-TRACKER]"
set "RULE=════════════════════════════════════════"
set "VERSION_FILE=VERSION.md"
set "UPD=%ROOT_DIR%\app\backend\updater.py"

REM -- Arguments, pass 1 (flags; KEY=VALUE pairs are queued and applied in step 1) --
set "DRY_RUN=0"
set "OPEN_BROWSER=1"
set "RESET_VENV=0"
set "NO_UPDATE=0"
set "ARGN=0"

:parse_args
if "%~1"=="" goto :args_done
set "_a=%~1"
if /i "!_a!"=="--check"      (set "DRY_RUN=1"      & shift & goto :parse_args)
if /i "!_a!"=="--no-browser" (set "OPEN_BROWSER=0" & shift & goto :parse_args)
if /i "!_a!"=="--reset-venv" (set "RESET_VENV=1"   & shift & goto :parse_args)
if /i "!_a!"=="--no-update"  (set "NO_UPDATE=1"    & shift & goto :parse_args)
if /i "!_a!"=="-h"           goto :help
if /i "!_a!"=="--help"       goto :help
if "!_a!"=="/?"              goto :help
if "!_a:~0,2!"=="--" (echo Unknown option: !_a! ^(see start.bat --help^) & exit /b 2)
REM KEY=VALUE written in quotes arrives as one argument ...
set "_t=!_a:*==!"
if not "!_t!"=="!_a!" (
  for /f "tokens=1* delims==" %%K in ("!_a!") do (
    set /a ARGN+=1
    set "ARGK_!ARGN!=%%K"
    set "ARGV_!ARGN!=%%L"
  )
  shift & goto :parse_args
)
REM ... and written without quotes, cmd.exe splits it at the = sign into KEY and VALUE.
if not "%~2"=="" (
  set /a ARGN+=1
  set "ARGK_!ARGN!=%~1"
  set "ARGV_!ARGN!=%~2"
  shift & shift & goto :parse_args
)
echo Unknown argument: !_a! ^(see start.bat --help^)
exit /b 2

:help
for /f "usebackq tokens=* delims=" %%L in (`findstr /b /c:"::|" "%~f0"`) do (
  set "_h=%%L"
  echo(!_h:~4!
)
exit /b 0

:args_done

REM ===========================================================================
REM :begin is also where the launcher starts over after an update was installed.
REM ===========================================================================
:begin
set "PYTHON="
set "UPD_RESULT="
mkdir "%ROOT_DIR%\runtime\logs" 2>nul
set "LOG_FILE=%ROOT_DIR%\runtime\logs\start.log"
set "TMPF=%TEMP%\tt_start_%RANDOM%.tmp"
if exist "!LOG_FILE!" for %%F in ("!LOG_FILE!") do if %%~zF GTR 1048576 move /y "!LOG_FILE!" "!LOG_FILE!.old" >nul

set "VERSION=unknown"
if exist "%ROOT_DIR%\%VERSION_FILE%" set /p VERSION=<"%ROOT_DIR%\%VERSION_FILE%"
set "VERSION=!VERSION: =!"

set "NOW=%DATE% %TIME%"
for /f "usebackq delims=" %%D in (`powershell -NoProfile -Command "(Get-Date).ToString('yyyy-MM-dd HH:mm:ss')" 2^>nul`) do set "NOW=%%D"

call :say "%RULE%"
call :say " %APP_NAME% startup"
call :say " Version : v!VERSION!"
call :say " Root dir: !ROOT_DIR!"
call :say " System  : Windows %PROCESSOR_ARCHITECTURE%"
call :say " Date    : !NOW!"
call :say "%RULE%"

REM -- 1. Configuration ------------------------------------------------------
call :blank
call :say "[1/6] Configuration..."
mkdir "%ROOT_DIR%\runtime\cache" 2>nul
set "PYTHONPYCACHEPREFIX=%ROOT_DIR%\runtime\cache\pycache"
for /l %%I in (1,1,!ARGN!) do call :apply_arg "!ARGK_%%I!" "!ARGV_%%I!"
if "!NO_BROWSER!"=="1" set "OPEN_BROWSER=0"
if "!AK_LAUNCHER!"=="1" set "OPEN_BROWSER=0"
call :ok "Settings read (log: runtime\logs\start.log)."

REM -- 2. Python -------------------------------------------------------------
call :blank
call :say "[2/6] Locating Python 3.10+..."
if defined TT_PYTHON goto :py_override
call :try_py python3.12
call :try_py python3.13
call :try_py python3.11
call :try_py python3.10
call :try_py python3.14
call :try_py python3
call :try_py python
call :try_py py -3
goto :py_check
:py_override
"!TT_PYTHON!" -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 (
  call :err "TT_PYTHON=!TT_PYTHON! is not a Python 3.10+ interpreter"
  goto :fail
)
set "PYTHON=!TT_PYTHON!"
:py_check
if not defined PYTHON goto :py_missing
call :pyver "!PYTHON!"
call :say "  Found: !PYVER! at !PYTHON!"
goto :py_done
:py_missing
call :err "Python 3.10+ was not found. Install it once, then run start.bat again:"
call :say "    https://www.python.org/downloads/   (tick Add python.exe to PATH)"
call :say "    or:  winget install Python.Python.3.12"
goto :fail
:py_done

REM -- 3. Virtual environment ------------------------------------------------
call :blank
call :say "[3/6] Virtual environment..."
set "VENV=%ROOT_DIR%\runtime\venv"
if defined TT_VENV set "VENV=!TT_VENV!"
set "VPY=!VENV!\Scripts\python.exe"
call :say "  venv path: !VENV!"
if "!RESET_VENV!"=="1" if exist "!VENV!\" (
  call :say "  --reset-venv: removing the old venv..."
  rmdir /s /q "!VENV!"
)
if not exist "!VENV!\" goto :venv_create
"!VPY!" -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 goto :venv_rebuild
"!VPY!" -m pip --version >nul 2>&1
if errorlevel 1 goto :venv_rebuild
call :pyver "!VPY!"
call :say "  Existing venv OK: !PYVER!"
goto :venv_ready
:venv_rebuild
call :say "  Rebuilding venv (its Python is missing or too old)..."
rmdir /s /q "!VENV!"
:venv_create
call :say "  Creating new venv..."
mkdir "%ROOT_DIR%\runtime" 2>nul
"!PYTHON!" -m venv "!VENV!"
if errorlevel 1 (
  call :err "Could not create the virtual environment."
  goto :fail
)
:venv_ready
set "VIRTUAL_ENV=!VENV!"
set "PATH=!VENV!\Scripts;%PATH%"
call :pyver "!VPY!"
call :say "  Active Python: !PYVER! at !VPY!"

REM -- 4. Dependencies -------------------------------------------------------
call :blank
call :say "[4/6] Installing / verifying dependencies..."
set "REQ=%ROOT_DIR%\requirements.txt"
if not exist "!REQ!" (
  call :err "requirements.txt not found in !ROOT_DIR!"
  goto :fail
)
set "STAMP=!VENV!\.req_stamp"
set "SIG="
"!VPY!" "!UPD!" sig "!REQ!" > "!TMPF!" 2>nul
set /p SIG=<"!TMPF!"
set "STAMP_VAL="
if exist "!STAMP!" set /p STAMP_VAL=<"!STAMP!"
set "DEPS_OK=0"
"!VPY!" -c "import fastapi, uvicorn, openpyxl, reportlab" >nul 2>&1
if not errorlevel 1 set "DEPS_OK=1"
if "!DEPS_OK!"=="1" if "!STAMP_VAL!"=="!SIG!" (
  call :ok "requirements.txt satisfied (unchanged since the last install) - skipping pip."
  goto :deps_done
)
set "ONLINE=0"
if not "!TT_OFFLINE!"=="1" (
  "!VPY!" "!UPD!" online > "!TMPF!" 2>&1
  findstr /c:"RESULT:online" "!TMPF!" >nul && set "ONLINE=1"
)
if "!ONLINE!"=="1" goto :deps_install
if "!DEPS_OK!"=="1" (
  call :warn "Offline - skipping dependency install; using the packages already in the venv."
  call :note "Run once with internet access after changing requirements.txt."
  goto :deps_done
)
call :err "No internet connection and the dependencies are not installed yet. Connect once and run start.bat again."
goto :fail
:deps_install
call :say "  Internet detected - installing requirements.txt (the first run can take a few minutes)..."
set "PIP_LOG=%TEMP%\tt_pip_%RANDOM%.log"
"!VPY!" -m pip install --quiet --disable-pip-version-check --upgrade pip >nul 2>&1
"!VPY!" -m pip install --disable-pip-version-check --prefer-binary --timeout 20 --retries 2 -r "!REQ!" > "!PIP_LOG!" 2>&1
if errorlevel 1 (
  powershell -NoProfile -Command "Get-Content -Tail 40 -LiteralPath $env:PIP_LOG"
  del "!PIP_LOG!" 2>nul
  call :err "pip install failed (see the output above). Fix the cause, then run start.bat again - it continues where it stopped."
  goto :fail
)
for /f "usebackq delims=" %%L in (`findstr /b /c:"Collecting" /c:"Successfully installed" "!PIP_LOG!"`) do call :pip_line "%%L"
del "!PIP_LOG!" 2>nul
"!VPY!" -c "import fastapi, uvicorn, openpyxl, reportlab" >nul 2>&1
if errorlevel 1 (
  call :err "Packages installed but could not be imported. Run start.bat --reset-venv"
  goto :fail
)
>"!STAMP!" echo !SIG!
"!VPY!" -m pip freeze > "%ROOT_DIR%\runtime\freeze.txt" 2>nul
call :ok "Dependencies installed (exact versions saved in runtime\freeze.txt)."
:deps_done

REM -- 5. Optional features and environment checks ---------------------------
call :blank
call :say "[5/6] Optional features and environment checks..."
if defined TT_DB_PATH (
  call :ok "Database: !TT_DB_PATH!"
) else (
  call :ok "Database: !ROOT_DIR!\data\database\timetracker.db"
)
call :ok "Invoices are saved in: !ROOT_DIR!\data\invoices"

REM A .bat file cannot carry an icon, a shortcut can: create "Time Tracker.lnk" once (copy it to the Desktop or pin it).
set "TT_LNK=!ROOT_DIR!\Time Tracker.lnk"
if not exist "!TT_LNK!" (
  set "TT_BAT=!ROOT_DIR!\start.bat"
  set "TT_ICO=!ROOT_DIR!\app\frontend\static\icons\app.ico"
  powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:TT_LNK); $s.TargetPath=$env:TT_BAT; $s.WorkingDirectory=$env:ROOT_DIR; $s.IconLocation=$env:TT_ICO; $s.Description='Time Tracker'; $s.Save()" >nul 2>&1
  if exist "!TT_LNK!" (
    call :ok "Shortcut with the app icon created: Time Tracker.lnk (copy it to the Desktop or pin it to the taskbar)."
  ) else (
    call :warn "Could not create the shortcut with the app icon (not important)."
  )
)

REM GitHub update: the repository comes from TT_GITHUB_REPO, the git origin remote, or Settings.
REM updater.py prints human lines plus a final RESULT:code line (it never stops the launcher).
call :say "  GitHub update check..."
if "!NO_UPDATE!"=="1" (
  call :note "Skipped (--no-update)."
  goto :update_done
)
set "UPD_MODE=auto"
if "!DRY_RUN!"=="1" set "UPD_MODE=check"
REM The updater may replace this very file. cmd reads a batch file piece by piece, so everything that runs after
REM the updater is kept in ONE parenthesised block: cmd has read all of it before the updater starts.
(
  "!VPY!" "!UPD!" !UPD_MODE! > "!TMPF!" 2>&1
  for /f "usebackq delims=" %%L in ("!TMPF!") do call :upd_line "%%L"
  if "!UPD_RESULT!"=="updated" goto :restart_after_update
  if "!UPD_RESULT!"=="available" call :warn "An update is available - not installed because of --check."
  if "!UPD_RESULT!"=="current"   call :ok "No update needed."
  if "!UPD_RESULT!"=="error"     call :warn "The update did not run - the app starts as it is."
)
:update_done

REM -- 6. Start --------------------------------------------------------------
call :blank
call :say "[6/6] Starting %APP_NAME%..."
set "HOST=127.0.0.1"
set "PORT="
if defined AK_PORT set "PORT=!AK_PORT!"
if not defined PORT if defined TT_PORT set "PORT=!TT_PORT!"
if not defined PORT set "PORT=%DEFAULT_PORT%"
echo !PORT!| findstr /r "^[0-9][0-9]*$" >nul
if errorlevel 1 (
  call :err "TT_PORT (or AK_PORT) must be a number, got: !PORT!"
  goto :fail
)
set "TT_PORT=!PORT!"
"!VPY!" "!UPD!" portbusy !HOST! !PORT! > "!TMPF!" 2>&1
findstr /c:"RESULT:busy" "!TMPF!" >nul
if not errorlevel 1 (
  set /a NEXTPORT=!PORT!+1
  call :err "Port !PORT! is already in use - is another copy of %APP_NAME% running? Stop it, or use: start.bat TT_PORT=!NEXTPORT!"
  goto :fail
)
set "URL=http://!HOST!:!PORT!"

if "!DRY_RUN!"=="1" (
  call :blank
  call :say "%RULE%"
  call :say " --check finished: environment is ready. The app was NOT started."
  call :say "%RULE%"
  del "!TMPF!" 2>nul
  exit /b 0
)

call :blank
call :say "%RULE%"
call :say " Open: !URL!"
call :say " Startup log: runtime\logs\start.log"
call :say " Press Ctrl-C to stop."
call :say "%RULE%"
call :blank

del "!TMPF!" 2>nul
cd /d "%ROOT_DIR%"
if "!OPEN_BROWSER!"=="1" start "" /min powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep 2; Start-Process '!URL!'"
"!VPY!" -m uvicorn main:app --app-dir app/backend --host !HOST! --port !PORT!
set "RC=!ERRORLEVEL!"
REM Exit code 75 = the app installed an update from its Settings and asks for a restart.
if "!RC!"=="75" (
  call :blank
  call :say "Update installed from inside the app - restarting..."
  goto :begin
)
exit /b !RC!

:restart_after_update
call :ok "Update installed. Restarting %APP_NAME% with the new version..."
call :blank
set "TT_JUST_UPDATED=1"
goto :begin

REM ===========================================================================
REM Subroutines
REM ===========================================================================
:say
set "_t=%~1"
echo !LOG_PREFIX! !_t!
>>"!LOG_FILE!" echo !LOG_PREFIX! !_t!
exit /b 0

:blank
echo.
>>"!LOG_FILE!" echo.
exit /b 0

:ok
call :say "  ✅ %~1"
exit /b 0

:note
call :say "  ○  %~1"
exit /b 0

:warn
call :say "  ⚠  %~1"
exit /b 0

:err
echo.
echo !LOG_PREFIX! ❌ ERROR: %~1
>>"!LOG_FILE!" echo !LOG_PREFIX! ERROR: %~1
exit /b 0

:fail
echo !LOG_PREFIX!    Full startup log: !LOG_FILE!
del "!TMPF!" 2>nul
if "!DBLCLICK!"=="1" pause
exit /b 1

:pip_line
set "_l=%~1"
call :say "    ↳ !_l:~0,110!"
exit /b 0

:upd_line
set "_l=%~1"
if "!_l:~0,7!"=="RESULT:" (
  set "UPD_RESULT=!_l:~7!"
  exit /b 0
)
call :say "!_l!"
exit /b 0

:pyver
set "PYVER="
"%~1" --version > "!TMPF!" 2>&1
set /p PYVER=<"!TMPF!"
exit /b 0

:try_py
if defined PYTHON exit /b 0
%* -c "import sys; sys.exit(0 if sys.version_info[:2] >= (3, 10) else 1)" >nul 2>&1
if errorlevel 1 exit /b 0
for /f "delims=" %%P in ('%* -c "import sys; print(sys.executable)" 2^>nul') do set "PYTHON=%%P"
exit /b 0

:apply_arg
set "_k=%~1"
set "_v=%~2"
echo !_k!| findstr /r /c:"^[A-Za-z_][A-Za-z0-9_]*$" >nul
if errorlevel 1 (
  call :warn "Ignoring malformed argument: %~1"
  exit /b 0
)
for %%X in (PATH PATHEXT COMSPEC SYSTEMROOT SYSTEMDRIVE WINDIR USERPROFILE APPDATA TEMP TMP) do (
  if /i "!_k!"=="%%X" (
    call :warn "Ignoring unsupported argument: %~1"
    exit /b 0
  )
)
if /i "!_k:~0,6!"=="PYTHON" (
  call :warn "Ignoring unsupported argument: %~1"
  exit /b 0
)
set "!_k!=!_v!"
call :note "!_k! = !_v!"
exit /b 0
