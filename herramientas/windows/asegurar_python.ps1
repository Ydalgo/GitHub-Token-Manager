# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
<#
.SYNOPSIS
    Descarga e instala Python 3.12.10 embebido oficial en runtime\python\
    con verificacion criptografica SHA-256 (ADR-0002).
#>
param(
    [Parameter(Mandatory = $false)]
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
)

$ErrorActionPreference = "Stop"

$Root = $ProjectRoot.TrimEnd("\", "/")
$RuntimeDir = Join-Path $Root "runtime\python"
$PythonExe = Join-Path $RuntimeDir "python.exe"

if (Test-Path $PythonExe) {
    try {
        & $PythonExe -c "import sys; raise SystemExit(0)" 2>$null
        if ($LASTEXITCODE -eq 0) {
            Write-Host "[GTM] Python embebido ya esta listo en $RuntimeDir"
            exit 0
        }
    } catch {
        # Continuar con reinstalacion si el ejecutable no responde
    }
}

$Arch = ($env:PROCESSOR_ARCHITECTURE | Out-String).Trim().ToUpperInvariant()
if ($Arch -eq "AMD64" -or $Arch -eq "X86_64" -or [string]::IsNullOrEmpty($Arch)) {
    $PackageName = "python-3.12.10-embed-amd64.zip"
    $Url = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-embed-amd64.zip"
    $ExpectedSha256 = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
} else {
    Write-Host "[ERROR] Arquitectura no soportada para descarga automatica: $Arch"
    Write-Host "        Instala Python 3.12+ manualmente desde https://www.python.org/downloads/"
    exit 1
}

$DownloadsDir = Join-Path $Root "datos\descargas"
$ZipPath = Join-Path $DownloadsDir $PackageName

New-Item -ItemType Directory -Force -Path $DownloadsDir | Out-Null
New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null

Write-Host "[GTM] Descargando $PackageName desde python.org..."
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
Invoke-WebRequest -Uri $Url -OutFile $ZipPath -UseBasicParsing

Write-Host "[GTM] Verificando integridad SHA-256..."
$ActualSha256 = (Get-FileHash -Path $ZipPath -Algorithm SHA256).Hash.ToLowerInvariant()
if ($ActualSha256 -ne $ExpectedSha256) {
    Remove-Item -Force -ErrorAction SilentlyContinue $ZipPath
    Write-Host "[ERROR] Integridad SHA-256 fallida para $PackageName."
    Write-Host "        Esperado: $ExpectedSha256"
    Write-Host "        Obtenido: $ActualSha256"
    exit 1
}

Write-Host "[GTM] Extrayendo Python embebido en $RuntimeDir..."
Expand-Archive -Path $ZipPath -DestinationPath $RuntimeDir -Force
Remove-Item -Force -ErrorAction SilentlyContinue $ZipPath

# Configurar python*._pth para que encuentre src\ sin depender del sistema (ADR-0002)
$Utf8NoBom = New-Object System.Text.UTF8Encoding $false
Get-ChildItem -Path $RuntimeDir -Filter "python*._pth" | ForEach-Object {
    $Lines = Get-Content -Path $_.FullName -Encoding UTF8 | ForEach-Object {
        if ($_ -eq "../../src") { "..\..\src" } else { $_ }
    }
    if ($Lines -notcontains "..\..\src") {
        $Lines = @("..\..\src") + @($Lines)
    }
    [System.IO.File]::WriteAllLines($_.FullName, [string[]]$Lines, $Utf8NoBom)
}

Write-Host "[GTM] Python embebido instalado y verificado correctamente."
exit 0
