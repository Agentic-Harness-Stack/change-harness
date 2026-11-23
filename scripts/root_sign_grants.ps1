$ErrorActionPreference = "Stop"

$Repo = "E:\source_code\change-harness"
$RootKey = "D:\secure\offline\change-harness-root-2026.pem"
$RootPub = Join-Path $Repo "root\trustees.public.pem"
$Policy = Join-Path $Repo "root\standing-grants.json"
$Bundle = Join-Path $Repo "root\standing-grants.bundle"
$Cosign = "C:\Users\ADMINI~1\AppData\Local\Temp\kilo\cosign\cosign.exe"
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

if (-not (Test-Path -LiteralPath $RootKey)) { throw "Root key not found: $RootKey" }
if (-not (Test-Path -LiteralPath $Policy)) { throw "Trust policy not found: $Policy" }
if (-not (Test-Path -LiteralPath $Cosign)) { throw "cosign not found: $Cosign" }

New-Item -ItemType Directory -Path $TempDir -Force | Out-Null
& $Cosign signing-config create --no-default-fulcio --no-default-oidc --no-default-rekor --no-default-tsa --out $SigningConfig 2>$null

$Secure = Read-Host "Enter root key passphrase" -AsSecureString
$Plain = ConvertFrom-SecureStringPlain $Secure
try {
    $Plain | & node (Join-Path $Repo "scripts\root_decrypt_key.mjs") --key $RootKey --out $PlainKey | Out-Null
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
Write-Host "Root standing grant signed: $Bundle"
Read-Host "Press Enter to close"
