@echo off
setlocal EnableExtensions
set "HERE=%~dp0"
set "PYTHONPATH=%HERE%src"
set "EMBED_PY=%HERE%runtime\python\python.exe"
set "PYTHON_BIN="
set "SIN_ARGS=0"
if "%~1"=="" set "SIN_ARGS=1"

rem 1. Preferir Python embebido si existe y tiene PyJWT (ADR-0002)
if exist "%EMBED_PY%" (
    "%EMBED_PY%" -c "import jwt" >nul 2>nul
    if not errorlevel 1 (
        set "PYTHON_BIN=%EMBED_PY%"
        set "PATH=%HERE%runtime\python;%PATH%"
    )
)

rem 2. Si el embebido no tiene PyJWT, buscar un Python real en PATH que si lo tenga
if not defined PYTHON_BIN (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        if not defined PYTHON_BIN (
            "%%P" -c "import sys, jwt; raise SystemExit(0)" >nul 2>nul
            if not errorlevel 1 set "PYTHON_BIN=%%P"
        )
    )
)

rem 3. Si ninguno tiene PyJWT, usar el Python embebido si existe
if not defined PYTHON_BIN (
    if exist "%EMBED_PY%" (
        set "PYTHON_BIN=%EMBED_PY%"
        set "PATH=%HERE%runtime\python;%PATH%"
    )
)

rem 4. Si no existe embebido, buscar cualquier Python real en PATH (ignorando el stub de Microsoft Store)
if not defined PYTHON_BIN (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        if not defined PYTHON_BIN (
            "%%P" -c "import sys; raise SystemExit(0)" >nul 2>nul
            if not errorlevel 1 set "PYTHON_BIN=%%P"
        )
    )
)

rem 5. Si no hay Python en el equipo, descargar Python embebido oficial verificado por SHA-256
if not defined PYTHON_BIN (
    echo.
    echo ========================================================================
    echo   GitHub Token Manager - Preparacion automatica inicial
    echo ========================================================================
    echo   No se encontro Python en este equipo.
    echo   Se descargara Python 3.12.10 embebido oficial en runtime\python\
    echo   para que puedas usar el programa sin instalar nada en el sistema.
    echo.
    powershell -NoProfile -ExecutionPolicy Bypass -File "%HERE%herramientas\windows\asegurar_python.ps1" -ProjectRoot "%HERE%"
    if errorlevel 1 (
        echo.
        echo [ERROR] No se pudo preparar Python embebido automaticamente.
        echo         Comprueba tu conexion a internet o instala Python 3.12+ desde:
        echo         https://www.python.org/downloads/
        echo.
        if "%SIN_ARGS%"=="1" pause
        exit /b 1
    )
    if exist "%EMBED_PY%" (
        set "PYTHON_BIN=%EMBED_PY%"
        set "PATH=%HERE%runtime\python;%PATH%"
    )
)

if not defined PYTHON_BIN (
    echo.
    echo [ERROR] No se encontro ningun interprete de Python valido.
    if "%SIN_ARGS%"=="1" pause
    exit /b 1
)

if "%SIN_ARGS%"=="1" (
    "%PYTHON_BIN%" -c "import jwt" >nul 2>nul
    if errorlevel 1 (
        echo [AVISO] PyJWT no esta instalado en "%PYTHON_BIN%".
        echo         Para usar GitHub Apps ^(RS256^), ejecuta:
        echo           "%PYTHON_BIN%" -m pip install PyJWT cryptography
        echo.
    )
    "%PYTHON_BIN%" -m github_token_manager inicio
    set "RC=%ERRORLEVEL%"
    if not "%RC%"=="0" (
        echo.
        echo [AVISO] El asistente termino con codigo %RC%.
        echo         Revisa los mensajes anteriores antes de cerrar esta ventana.
        pause
    )
    exit /b %RC%
) else (
    "%PYTHON_BIN%" -m github_token_manager %*
    exit /b %ERRORLEVEL%
)
