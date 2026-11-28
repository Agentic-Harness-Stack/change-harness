param(
    [string]$Repo = (Get-Location).Path,
    [string]$KeyOut = "$HOME\change-harness-root.pem",
    [string]$PublicOut,
    [string]$Cosign = "cosign"
)

$ErrorActionPreference = "Stop"

$Repo = (Resolve-Path -LiteralPath $Repo).Path
if (-not $PublicOut) { $PublicOut = Join-Path $Repo "root\trustees.public.pem" }
$PublicOut = [System.IO.Path]::GetFullPath($PublicOut)
$KeyOut = [System.IO.Path]::GetFullPath($KeyOut)

if (-not (Test-Path -LiteralPath (Join-Path $Repo "root"))) {
    throw "Not a Change Harness checkout (no root/ directory): $Repo"
}
if ($KeyOut.StartsWith($Repo, [System.StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to write the private key inside the repository: $KeyOut"
}

function ConvertFrom-SecureStringPlain([Security.SecureString]$Value) {
    $Bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Value)
    try {
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($Bstr)
    }
    finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($Bstr)
    }
}

Write-Host "Change Harness root key ceremony"
Write-Host "Repository:  $Repo"
Write-Host "Private key: $KeyOut"
Write-Host "Public key:  $PublicOut"
Write-Host ""

New-Item -ItemType Directory -Force -Path (Split-Path -Parent $PublicOut) | Out-Null
New-Item -ItemType Directory -Force -Path (Split-Path -Parent $KeyOut) | Out-Null

$First = Read-Host "Enter root passphrase (at least 16 characters)" -AsSecureString
$Second = Read-Host "Confirm root passphrase" -AsSecureString
$Plain = ConvertFrom-SecureStringPlain $First
$Confirm = ConvertFrom-SecureStringPlain $Second

try {
    if ($Plain.Length -lt 16) {
        throw "Passphrase must be at least 16 characters."
    }
    if ($Plain -ne $Confirm) {
        throw "Passphrases do not match."
    }
    $Plain | & node (Join-Path $Repo "scripts\root_keygen.mjs") `
        --key-out $KeyOut `
        --public-out $PublicOut `
        --passphrase-stdin
    if ($LASTEXITCODE -ne 0) { throw "root key generation failed" }
}
finally {
    $Plain = $null
    $Confirm = $null
    Remove-Variable First, Second -ErrorAction SilentlyContinue
}

Write-Host ""
Write-Host "Done. Keep the private key offline and send only the fingerprint."
Read-Host "Press Enter to close"
