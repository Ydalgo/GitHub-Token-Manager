@echo off
REM Lanzador de GitHub Token Manager para Windows (interpretes sin PowerShell).
REM Uso:  gtm doctor --network

setlocal
set "HERE=%~dp0"
set "PYTHONPATH=%HERE%src"
python -m github_token_manager %*
exit /b %ERRORLEVEL%
