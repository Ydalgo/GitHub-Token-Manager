@echo off
setlocal
set "HERE=%~dp0"
set "PYTHONPATH=%HERE%src"
set "PYTHON_BIN=python"
if exist "%HERE%runtime\python\python.exe" set "PYTHON_BIN=%HERE%runtime\python\python.exe"
if "%~1"=="" (
    "%PYTHON_BIN%" -m github_token_manager menu
) else (
    "%PYTHON_BIN%" -m github_token_manager %*
)
exit /b %ERRORLEVEL%
