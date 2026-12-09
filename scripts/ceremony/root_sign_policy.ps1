param(
    [string]$Repo = (Get-Location).Path,
    [string]$RootKey = "$HOME\change-harness-root.pem",
    [string]$Policy,
    [string]$RootPub,
    [string]$Bundle,
    [string]$Cosign = "cosign"
)

$ErrorActionPreference = "Stop"

$Repo = (Resolve-Path -LiteralPath $Repo).Path
if (-not $Policy) { $Policy = Join-Path $Repo "root\trust-policy.json" }
if (-not $RootPub) { $RootPub = Join-Path $Repo "root\trustees.public.pem" }
if (-not $Bundle) { $Bundle = Join-Path $Repo "root\trust-policy.bundle" }
$RootKey = [System.IO.Path]::GetFullPath($RootKey)
$TempDir = Join-Path $env:TEMP ("change-harness-root-sign-" + [guid]::NewGuid().ToString("N"))
$PlainKey = Join-Path $TempDir "plain.key"
$CosignKey = Join-Path $TempDir "cosign-root.key"
$SigningConfig = Join-Path $TempDir "signing-config.json"

function ConvertFrom-SecureStringPlain([Security.SecureString]$Value) {
    $Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Value)
    try {
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Bstr)
    }
    finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}

if (-not (Test-Path -LiteralPath $RootKey)) { throw "Root key not found: $RootKey (pass -RootKey)" }
if (-not (Test-Path -LiteralPath $Policy)) {
    throw "Trust policy not found: $Policy (create it from root/trust-policy.example.json, see docs/operations/start/consumer-root.md step 6)"
}
if (-not (Test-Path -LiteralPath $RootPub)) { throw "Trustee public key not found: $RootPub (pass -RootPub)" }
if (-not (Get-Command $Cosign -ErrorAction SilentlyContinue)) {
    throw "cosign not found: $Cosign (pass -Cosign with the path to cosign)"
}

New-Item -ItemType Directory -Path $TempDir -Force | Out-Null
& $Cosign signing-config create --no-default-fulcio --no-default-oidc --no-default-rekor --no-default-tsa --out $SigningConfig 2>$null

$Secure = Read-Host "Enter root key passphrase" -AsSecureString
$Plain = ConvertFrom-SecureStringPlain $Secure
try {
    $Plain | & node (Join-Path $Repo "scripts\ceremony\root_decrypt_key.mjs") --key $RootKey --out $PlainKey | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "root key decryption failed" }

    $env:COSIGN_PASSWORD = $Plain
    & $Cosign import-key-pair --key $PlainKey --output-key-prefix (Join-Path $TempDir "cosign-root") --yes
    if ($LASTEXITCODE -ne 0) { throw "root key import failed" }

    & $Cosign sign-blob --key $CosignKey --bundle $Bundle --signing-config $SigningConfig $Policy
    if ($LASTEXITCODE -ne 0) { throw "root policy signing failed" }

    & $Cosign verify-blob --key $RootPub --bundle $Bundle --insecure-ignore-tlog=true $Policy
    if ($LASTEXITCODE -ne 0) { throw "root policy verification failed" }
}
finally {
    Remove-Item Env:COSIGN_PASSWORD -ErrorAction SilentlyContinue
    $Plain = $null
    Remove-Variable Secure -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $TempDir -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host ""
Write-Host "Root trust policy signed: $Bundle"
Read-Host "Press Enter to close"
