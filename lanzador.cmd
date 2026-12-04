@echo off
setlocal
set "HERE=%~dp0"
set "PYTHONPATH=%HERE%src"
set "PYTHON_BIN=python"
where python >nul 2>nul
if errorlevel 1 (
    if exist "%HERE%runtime\python\python.exe" (
        set "PYTHON_BIN=%HERE%runtime\python\python.exe"
        set "PATH=%HERE%runtime\python;%PATH%"
    )
)
if "%~1"=="" (
    "%PYTHON_BIN%" -m github_token_manager menu
) else (
    "%PYTHON_BIN%" -m github_token_manager %*
)
exit /b %ERRORLEVEL%
