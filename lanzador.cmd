@echo off
setlocal
set "HERE=%~dp0"
set "RUST_BIN="
if /i "%GTM_USE_RUST%"=="1" (
    if exist "%HERE%compilaciones\gtm-windows-x86_64.exe" (
        set "RUST_BIN=%HERE%compilaciones\gtm-windows-x86_64.exe"
    ) else if exist "%HERE%src\rust\target\release\gtm.exe" (
        set "RUST_BIN=%HERE%src\rust\target\release\gtm.exe"
    )
)
if defined RUST_BIN (
    if "%~1"=="" (
        "%RUST_BIN%" menu
    ) else (
        "%RUST_BIN%" %*
    )
    exit /b %ERRORLEVEL%
)
set "PYTHONPATH=%HERE%src"
where python >nul 2>&1
if %ERRORLEVEL%==0 (
    set "PYTHON_BIN=python"
) else if exist "%HERE%runtime\python\python.exe" (
    set "PYTHON_BIN=%HERE%runtime\python\python.exe"
    set "PATH=%HERE%runtime\python;%PATH%"
) else (
    set "PYTHON_BIN=python"
)
if "%~1"=="" (
    "%PYTHON_BIN%" -m github_token_manager menu
) else (
    "%PYTHON_BIN%" -m github_token_manager %*
)
exit /b %ERRORLEVEL%
