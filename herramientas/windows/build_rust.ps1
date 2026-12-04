# Compila el binario nativo Rust para Windows, genera .sha256 y opcionalmente firma con signtool.exe.
$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$Manifest = Join-Path $Root "src\rust\Cargo.toml"
$OutDir = Join-Path $Root "compilaciones"
$TargetExe = Join-Path $Root "src\rust\target\release\gtm.exe"
$DestExe = Join-Path $OutDir "gtm-windows-x86_64.exe"

if (-not (Get-Command cargo -ErrorAction SilentlyContinue)) {
    $CargoBin = Join-Path $env:USERPROFILE ".cargo\bin"
    if (Test-Path $CargoBin) { $env:PATH = "$CargoBin;$env:PATH" }
}

cargo build --release --manifest-path $Manifest
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
Copy-Item -Force $TargetExe $DestExe

if ($env:GTM_SIGN_CERT_PFX -and (Get-Command signtool.exe -ErrorAction SilentlyContinue)) {
    $SignArgs = @("sign", "/fd", "SHA256", "/f", $env:GTM_SIGN_CERT_PFX)
    if ($env:GTM_SIGN_CERT_PASS) { $SignArgs += @("/p", $env:GTM_SIGN_CERT_PASS) }
    if ($env:GTM_SIGN_TIMESTAMP_URL) { $SignArgs += @("/tr", $env:GTM_SIGN_TIMESTAMP_URL, "/td", "SHA256") }
    $SignArgs += $DestExe
    & signtool.exe @SignArgs
}

$Hash = (Get-FileHash -Algorithm SHA256 $DestExe).Hash.ToLower()
"$Hash  gtm-windows-x86_64.exe" | Set-Content -Encoding ASCII "$DestExe.sha256"
Write-Output "Generado: $DestExe ($Hash)"
