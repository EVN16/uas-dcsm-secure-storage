# Creates Kubernetes Secrets from local material without writing secrets into the repo.
#   JWT secret : $env:JWT_SECRET if set, otherwise a fresh random 32-byte value
#   mTLS certs : certs/ca.crt + server certs (gateway, storage-primary, storage-backup)
param(
    [string]$Namespace = 'secure-storage',
    [string]$Python = '',
    [switch]$ForceRegenerateCerts
)
$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')

if (-not $Python) {
    $venvPy = Join-Path $root '.venv\Scripts\python.exe'
    $Python = if (Test-Path $venvPy) { $venvPy } else { 'python' }
}

Push-Location $root
try {
    $needed = @(
        'ca.crt', 'gateway.crt', 'gateway.key',
        'storage-primary.crt', 'storage-primary.key',
        'storage-backup.crt', 'storage-backup.key',
        'client.crt', 'client.key'
    )
    $missing = $needed | Where-Object { -not (Test-Path "certs\$_") }
    $staleSan = $false
    if (-not $missing -and -not $ForceRegenerateCerts) {
        $sanCheck = & $Python -c "from pathlib import Path; from cryptography import x509; c=x509.load_pem_x509_certificate(Path('certs/gateway.crt').read_bytes()); dns=set(c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)); req={'gateway','gateway.secure-storage.svc.cluster.local','gateway.uas-dcsm.svc.cluster.local'}; raise SystemExit(0 if req <= dns else 1)" 2>$null
        if ($LASTEXITCODE -ne 0) { $staleSan = $true }
    }

    if ($ForceRegenerateCerts -or $missing -or $staleSan) {
        Write-Host '==> generating mTLS certificates with Kubernetes cluster SANs'
        & $Python -m scripts.generate_certs
        if ($LASTEXITCODE -ne 0) { throw 'certificate generation failed' }
    }

    $jwt = $env:JWT_SECRET
    if (-not $jwt -or $jwt -eq 'CHANGE_ME') {
        $bytes = New-Object byte[] 32
        [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
        $jwt = [Convert]::ToBase64String($bytes)
    }

    $tmp = New-TemporaryFile
    try {
        # File-based input keeps the secret out of process command lines.
        [IO.File]::WriteAllText($tmp.FullName, $jwt, (New-Object Text.UTF8Encoding $false))
        kubectl create secret generic gateway-jwt -n $Namespace --from-file=JWT_SECRET=$($tmp.FullName) --dry-run=client -o yaml | kubectl apply -f -
        if ($LASTEXITCODE -ne 0) { throw 'creating gateway-jwt failed' }
    } finally { Remove-Item $tmp.FullName -Force }

    kubectl create secret generic gateway-mtls -n $Namespace `
        --from-file=ca.crt=certs\ca.crt `
        --from-file=gateway.crt=certs\gateway.crt `
        --from-file=gateway.key=certs\gateway.key `
        --dry-run=client -o yaml | kubectl apply -f -
    if ($LASTEXITCODE -ne 0) { throw 'creating gateway-mtls failed' }

    kubectl create secret generic storage-primary-mtls -n $Namespace `
        --from-file=ca.crt=certs\ca.crt `
        --from-file=storage-primary.crt=certs\storage-primary.crt `
        --from-file=storage-primary.key=certs\storage-primary.key `
        --dry-run=client -o yaml | kubectl apply -f -
    if ($LASTEXITCODE -ne 0) { throw 'creating storage-primary-mtls failed' }

    kubectl create secret generic storage-backup-mtls -n $Namespace `
        --from-file=ca.crt=certs\ca.crt `
        --from-file=storage-backup.crt=certs\storage-backup.crt `
        --from-file=storage-backup.key=certs\storage-backup.key `
        --dry-run=client -o yaml | kubectl apply -f -
    if ($LASTEXITCODE -ne 0) { throw 'creating storage-backup-mtls failed' }

    Write-Host "Secrets gateway-jwt, gateway-mtls, storage-primary-mtls, and storage-backup-mtls applied in namespace '$Namespace'."
} finally { Pop-Location }
