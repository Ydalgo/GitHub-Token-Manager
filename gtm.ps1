#!/usr/bin/env pwsh
# Lanzador de GitHub Token Manager para Windows.
# Uso:  .\gtm.ps1 doctor --network
#       .\gtm.ps1 whoami --token <TOKEN>
#       .\gtm.ps1 platform
#
# No instala nada ni modifica el entorno: solo prepara la ruta del paquete
# y ejecuta el programa con el Python disponible.

$ErrorActionPreference = 'Stop'

$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$src = Join-Path $here 'src'

if (-not (Test-Path (Join-Path $src 'github_token_manager'))) {
    Write-Error "No se encuentra el paquete en $src. Ejecuta el lanzador desde la raiz del repositorio."
    exit 1
}

$env:PYTHONPATH = $src
& python -m github_token_manager @args
exit $LASTEXITCODE
