@echo off
setlocal
set "PYTHONPATH=%~dp0src"
if "%~1"=="" (
    python -m github_token_manager menu
) else (
    python -m github_token_manager %*
)
exit /b %ERRORLEVEL%
