# Builds the two images used by the Kubernetes manifests.
#   .\k8s\scripts\build-images.ps1                 # build only
#   .\k8s\scripts\build-images.ps1 -Load kind      # build + load into a kind cluster
#   .\k8s\scripts\build-images.ps1 -Load minikube  # build + load into minikube
#   .\k8s\scripts\build-images.ps1 -Scan           # also run Trivy if installed (bonus)
param(
    [ValidateSet('none', 'kind', 'minikube')][string]$Load = 'none',
    [string]$Tag = 'uas',
    [switch]$Scan
)
$ErrorActionPreference = 'Stop'
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
Push-Location $root
try {
    $images = @{
        "secure-storage/gateway:$Tag" = 'gateway/Dockerfile'
        "secure-storage/storage:$Tag" = 'storage/Dockerfile'
    }
    foreach ($img in $images.Keys) {
        Write-Host "==> docker build $img"
        docker build -f $images[$img] -t $img .
        if ($LASTEXITCODE -ne 0) { throw "docker build failed for $img" }

        if ($Scan) {
            if (Get-Command trivy -ErrorAction SilentlyContinue) {
                trivy image --severity HIGH,CRITICAL --exit-code 0 $img
            } else {
                Write-Warning 'trivy not found; skipping image scan.'
            }
        }
        switch ($Load) {
            'kind'     { kind load docker-image $img }
            'minikube' { minikube image load $img }
        }
        if ($LASTEXITCODE -ne 0) { throw "loading $img into $Load failed" }
    }
    Write-Host 'Images ready.'
} finally { Pop-Location }
