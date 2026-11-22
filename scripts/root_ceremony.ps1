$ErrorActionPreference = "Stop"

$Repo = "E:\source_code\change-harness"
$KeyOut = "D:\secure\offline\change-harness-root-2026.pem"
$PublicOut = Join-Path $Repo "root\trustees.public.pem"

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
Write-Host "Private key: $KeyOut"
Write-Host "Public key:  $PublicOut"
Write-Host ""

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
}
finally {
    $Plain = $null
    $Confirm = $null
    Remove-Variable First, Second -ErrorAction SilentlyContinue
}

Write-Host ""
Write-Host "Done. Keep the private key offline and send only the fingerprint."
Read-Host "Press Enter to close"
