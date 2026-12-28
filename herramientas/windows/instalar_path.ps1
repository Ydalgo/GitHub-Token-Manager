# SPDX-FileCopyrightText: 2026 Ydalgo
# SPDX-License-Identifier: AGPL-3.0-or-later OR EUPL-1.2
# Registra un shim `gtm.cmd` en %USERPROFILE%\.local\bin y lo anade al PATH del usuario.
# Tambien detecta colisiones con otros ejecutables `gtm` en PATH que puedan ocultar el shim.

param(
    [switch]$SoloVerificar
)

$ErrorActionPreference = "Stop"

function Normalize-PathSafe {
    param([string]$PathValue)
    if ([string]::IsNullOrWhiteSpace($PathValue)) {
        return ""
    }
    try {
        return [System.IO.Path]::GetFullPath($PathValue).TrimEnd('\')
    } catch {
        return $PathValue.Trim().TrimEnd('\')
    }
}

function Test-GtmPathCollisions {
    param(
        [string]$ExpectedShim,
        [string]$RepoLocalShim
    )

    $ExpectedNorm = Normalize-PathSafe $ExpectedShim
    $RepoLocalNorm = Normalize-PathSafe $RepoLocalShim

    $RawCandidates = @()
    $Cmds = Get-Command gtm -All -ErrorAction SilentlyContinue
    foreach ($Cmd in $Cmds) {
        if ($Cmd.Source) {
            $RawCandidates += $Cmd.Source
        }
    }

    $Candidates = @()
    $Seen = @{}
    foreach ($Candidate in $RawCandidates) {
        $Norm = Normalize-PathSafe $Candidate
        $Key = $Norm.ToLowerInvariant()
        if ($Norm -and -not $Seen.ContainsKey($Key)) {
            $Seen[$Key] = $true
            $Candidates += $Norm
        }
    }

    $Others = @()
    foreach ($Candidate in $Candidates) {
        $Key = $Candidate.ToLowerInvariant()
        if ($Key -ne $ExpectedNorm.ToLowerInvariant() -and $Key -ne $RepoLocalNorm.ToLowerInvariant()) {
            $Others += $Candidate
        }
    }

    if ($Candidates.Count -eq 0) {
        Write-Warning "No se encontro 'gtm' en el PATH de la sesion actual. Abre una terminal nueva o revisa %USERPROFILE%\.local\bin."
        return
    }

    $First = $Candidates[0]
    $FirstKey = $First.ToLowerInvariant()
    $IsShadowed = ($FirstKey -ne $ExpectedNorm.ToLowerInvariant() -and $FirstKey -ne $RepoLocalNorm.ToLowerInvariant())

    if ($IsShadowed) {
        Write-Warning "Colision en PATH: 'gtm' resuelve primero a '$First' en lugar de '$ExpectedNorm'."
        Write-Warning "Si proviene de una instalacion previa o rota en Python/Anaconda, eliminalo o ejecuta 'pip uninstall github-token-manager' en ese entorno."
    } elseif ($Others.Count -gt 0) {
        Write-Warning "Se detectaron otros 'gtm' en PATH con menor prioridad: $($Others -join ', ')"
    } else {
        Write-Output "Verificacion PATH OK: 'gtm' resuelve a $ExpectedNorm"
    }
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Launcher = Join-Path $RepoRoot "lanzador.cmd"
$RepoLocalShim = Join-Path $RepoRoot "gtm.cmd"
if (-not (Test-Path $Launcher)) {
    throw "No se encontro lanzador.cmd en $RepoRoot"
}

$BinDir = Join-Path $env:USERPROFILE ".local\bin"
$ShimPath = Join-Path $BinDir "gtm.cmd"

if ($SoloVerificar) {
    Test-GtmPathCollisions -ExpectedShim $ShimPath -RepoLocalShim $RepoLocalShim
    exit 0
}

New-Item -ItemType Directory -Force -Path $BinDir | Out-Null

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
Test-GtmPathCollisions -ExpectedShim $ShimPath -RepoLocalShim $RepoLocalShim
Write-Output "Ahora puedes ejecutar directamente: gtm exec -- git push origin main"
