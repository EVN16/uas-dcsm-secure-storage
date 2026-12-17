# Deploys the whole stack to the current kubectl context.
#   .\k8s\scripts\deploy.ps1
$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$ns = 'secure-storage'
Push-Location $root
try {
    Write-Host "==> context: $(kubectl config current-context)"
    kubectl apply -f k8s/00-namespace.yaml
    if ($LASTEXITCODE -ne 0) { throw 'namespace apply failed' }

    & (Join-Path $PSScriptRoot 'create-secrets.ps1')

    kubectl apply -f k8s/
    if ($LASTEXITCODE -ne 0) { throw 'manifest apply failed' }

    kubectl rollout status statefulset/storage-backup -n $ns --timeout=180s
    kubectl rollout status statefulset/storage-primary -n $ns --timeout=180s
    kubectl rollout status deployment/gateway -n $ns --timeout=180s
    if ($LASTEXITCODE -ne 0) { throw 'rollout did not complete' }

    kubectl get pods -n $ns -o wide
    Write-Host 'Reach the gateway: kubectl port-forward -n secure-storage svc/gateway 50051:50051'
} finally { Pop-Location }
