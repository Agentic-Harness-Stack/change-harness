param(
    [string]$Repo = $(if ($env:CHANGE_HARNESS_REPO) { $env:CHANGE_HARNESS_REPO } else { (Get-Location).Path }),
    [string]$RootKey,
    [string]$RootPub,
    [string]$Policy,
    [string]$Bundle,
    [string]$Cosign = "cosign"
)

$ErrorActionPreference = "Stop"

# Every path resolves from -Repo (or CHANGE_HARNESS_REPO, or the current
# directory) plus an explicit override, so no machine layout is baked in and a
# missing value fails closed with a message that names the parameter to pass.
$Repo = (Resolve-Path -LiteralPath $Repo).Path
if (-not $RootKey) {
    if ($env:CHANGE_HARNESS_ROOT_KEY) {
        $RootKey = $env:CHANGE_HARNESS_ROOT_KEY
    }
    else {
        throw "Root key not given: pass -RootKey or set CHANGE_HARNESS_ROOT_KEY (the encrypted root key from the ceremony)"
    }
}
$RootKey = [System.IO.Path]::GetFullPath($RootKey)
if (-not $RootPub) { $RootPub = Join-Path $Repo "root\trustees.public.pem" }
if (-not $Policy) { $Policy = Join-Path $Repo "root\standing-grants.json" }
if (-not $Bundle) { $Bundle = Join-Path $Repo "root\standing-grants.bundle" }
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
    throw "Standing grants not found: $Policy (pass -Policy; run init_consumer_root.py --mode full to scaffold root/standing-grants.example.json)"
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
    if ($LASTEXITCODE -ne 0) { throw "root grant signing failed" }

    & $Cosign verify-blob --key $RootPub --bundle $Bundle --insecure-ignore-tlog=true $Policy
    if ($LASTEXITCODE -ne 0) { throw "root grant verification failed" }
}
finally {
    Remove-Item Env:COSIGN_PASSWORD -ErrorAction SilentlyContinue
    $Plain = $null
    Remove-Variable Secure -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $TempDir -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host ""
Write-Host "Root standing grant signed: $Bundle"
Read-Host "Press Enter to close"
