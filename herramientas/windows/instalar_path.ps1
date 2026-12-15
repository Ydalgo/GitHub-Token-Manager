# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
# Registra un shim `gtm.cmd` en %USERPROFILE%\.local\bin y lo anade al PATH del usuario.

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Launcher = Join-Path $RepoRoot "lanzador.cmd"
if (-not (Test-Path $Launcher)) {
    throw "No se encontro lanzador.cmd en $RepoRoot"
}

$BinDir = Join-Path $env:USERPROFILE ".local\bin"
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

$ShimPath = Join-Path $BinDir "gtm.cmd"
$ShimContent = "@echo off`r`ncall `"$Launcher`" %*`r`nexit /b %ERRORLEVEL%`r`n"
Set-Content -Path $ShimPath -Value $ShimContent -Encoding Ascii

$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
$Segments = @()
if ($UserPath) {
    $Segments = $UserPath -split ";" | Where-Object { $_ -and $_.Trim() -ne "" }
}

if ($Segments -notcontains $BinDir) {
    $NewPath = (@($Segments) + $BinDir) -join ";"
    [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
    if (($env:Path -split ";") -notcontains $BinDir) {
        $env:Path = "$env:Path;$BinDir"
    }
    Write-Output "Registrado en PATH de usuario: $BinDir"
} else {
    Write-Output "Ya estaba en PATH de usuario: $BinDir"
}

Write-Output "Shim listo en: $ShimPath"
Write-Output "Ahora puedes ejecutar directamente: gtm exec -- git push origin main"
