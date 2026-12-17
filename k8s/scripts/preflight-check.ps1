# Pre-flight readiness check before Kubernetes deployment or live UAS demo.
# Verifies: docker, kubectl, active cluster context, CNI NetworkPolicy support,
# local container images, Kubernetes Secrets, and local mTLS/Python client prerequisites.
param(
    [string]$Namespace = 'secure-storage',
    [string]$ImageTag = 'uas',
    [switch]$SkipClusterChecks
)
$ErrorActionPreference = 'Continue'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

$okCount = 0
$warnCount = 0
$failCount = 0

function Report-Ok($label, $detail = '') {
    $script:okCount++
    Write-Host ("[OK]   {0}{1}" -f $label, $(if ($detail) { " - $detail" } else { '' })) -ForegroundColor Green
}
function Report-Warn($label, $detail = '') {
    $script:warnCount++
    Write-Host ("[WARN] {0}{1}" -f $label, $(if ($detail) { " - $detail" } else { '' })) -ForegroundColor Yellow
}
function Report-Fail($label, $detail = '') {
    $script:failCount++
    Write-Host ("[FAIL] {0}{1}" -f $label, $(if ($detail) { " - $detail" } else { '' })) -ForegroundColor Red
}

Write-Host "=== Pre-Flight Check UAS DCSM (Namespace: $Namespace) ===" -ForegroundColor Cyan

# 1. Docker CLI and daemon
$dockerCmd = Get-Command docker -ErrorAction SilentlyContinue
if (-not $dockerCmd) {
    Report-Fail 'Docker CLI' 'docker tidak ditemukan di PATH (install Docker Desktop / Engine)'
} else {
    $dockerVer = (docker --version 2>&1) | Out-String
    docker info 1>$null 2>$null
    if ($LASTEXITCODE -eq 0) {
        Report-Ok 'Docker daemon' $dockerVer.Trim()
    } else {
        Report-Fail 'Docker daemon' 'docker CLI ada tetapi daemon belum berjalan (nyalakan Docker Desktop)'
    }

    # Check required local images
    foreach ($img in @("secure-storage/gateway:$ImageTag", "secure-storage/storage:$ImageTag")) {
        docker image inspect $img 1>$null 2>$null
        if ($LASTEXITCODE -eq 0) {
            Report-Ok "Local image $img" 'tersedia'
        } else {
            Report-Warn "Local image $img" 'belum dibuild; jalankan .\k8s\scripts\build-images.ps1'
        }
    }
}

# 2. Local Python & client mTLS certs
$venvPy = Join-Path $root '.venv\Scripts\python.exe'
$pyExe = if (Test-Path $venvPy) { $venvPy } elseif (Get-Command python -ErrorAction SilentlyContinue) { 'python' } else { '' }
if ($pyExe) {
    & $pyExe -c "import grpc, jwt, cryptography" 2>$null
    if ($LASTEXITCODE -eq 0) {
        Report-Ok 'Python client runtime' $pyExe
    } else {
        Report-Warn 'Python client runtime' 'grpc/jwt/cryptography belum lengkap; jalankan pip install -r requirements-dev.txt'
    }
} else {
    Report-Fail 'Python runtime' 'python tidak ditemukan di PATH atau .venv'
}

$certFiles = @('ca.crt', 'gateway.crt', 'gateway.key', 'storage-primary.crt', 'storage-backup.crt', 'client.crt', 'client.key')
$missingCerts = $certFiles | Where-Object { -not (Test-Path (Join-Path $root "certs\$_")) }
if ($missingCerts.Count -eq 0) {
    Report-Ok 'Local mTLS certificates' 'seluruh sertifikat CA, server (gateway/primary/backup), dan client tersedia'
} else {
    Report-Warn 'Local mTLS certificates' ("belum lengkap ({0}); jalankan python -m scripts.generate_certs" -f ($missingCerts -join ', '))
}

# 3. kubectl, cluster context, CNI NetworkPolicy, and Kubernetes Secrets
$kubectlCmd = Get-Command kubectl -ErrorAction SilentlyContinue
if (-not $kubectlCmd) {
    Report-Fail 'kubectl CLI' 'kubectl tidak ditemukan di PATH'
} elseif ($SkipClusterChecks) {
    Report-Ok 'kubectl CLI' $kubectlCmd.Source
    Report-Warn 'Cluster checks' 'dilewati (-SkipClusterChecks)'
} else {
    $ctx = (kubectl config current-context 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or -not $ctx) {
        Report-Fail 'Kubernetes context' 'tidak ada context aktif (periksa ~/.kube/config)'
    } else {
        Report-Ok 'Kubernetes context' $ctx

        $nodesRaw = kubectl get nodes --no-headers 2>&1
        if ($LASTEXITCODE -ne 0) {
            Report-Fail 'Cluster API reachability' (($nodesRaw | Out-String).Trim())
        } else {
            $nodeLines = @($nodesRaw | Where-Object { $_.Trim() -ne '' })
            $readyNodes = @($nodeLines | Where-Object { $_ -match '\sReady\s' })
            Report-Ok 'Cluster nodes' ("{0}/{1} node Ready" -f $readyNodes.Count, $nodeLines.Count)

            # CNI NetworkPolicy support detection
            $allSysPods = (kubectl get pods -A -o custom-columns=NS:.metadata.namespace,NAME:.metadata.name --no-headers 2>$null | Out-String)
            $enforcingCni = @()
            if ($allSysPods -match 'calico')      { $enforcingCni += 'Calico' }
            if ($allSysPods -match 'cilium')      { $enforcingCni += 'Cilium' }
            if ($allSysPods -match 'antrea')      { $enforcingCni += 'Antrea' }
            if ($allSysPods -match 'kube-router') { $enforcingCni += 'kube-router' }
            if ($allSysPods -match 'weave')       { $enforcingCni += 'Weave' }

            if ($enforcingCni.Count -gt 0) {
                Report-Ok 'CNI NetworkPolicy support' ("terdeteksi: {0}" -f ($enforcingCni -join ', '))
            } elseif ($allSysPods -match 'kindnet') {
                Report-Warn 'CNI NetworkPolicy support' 'TERDETEKSI kindnet (kind default) yang MENGABAIKAN NetworkPolicy! TC07 akan GAGAL kecuali CNI diganti ke Calico/Cilium.'
            } elseif ($allSysPods -match 'flannel') {
                Report-Warn 'CNI NetworkPolicy support' 'TERDETEKSI Flannel tanpa policy controller (NetworkPolicy tidak ditegakkan). Gunakan Calico/Cilium atau Canal.'
            } elseif ($ctx -match 'docker-desktop') {
                Report-Warn 'CNI NetworkPolicy support' 'Docker Desktop Kubernetes bawaan TIDAK menegakkan NetworkPolicy kecuali Calico/Cilium terpasang. Uji TC07 akan gagal di CNI bawaan.'
            } else {
                Report-Warn 'CNI NetworkPolicy support' 'CNI penegak NetworkPolicy (Calico/Cilium) tidak terdeteksi otomatis; pastikan CNI cluster mendukung NetworkPolicy sebelum demo TC07.'
            }

            # Namespace & Secrets readiness (metadata only, never secret contents)
            kubectl get namespace $Namespace 1>$null 2>$null
            if ($LASTEXITCODE -eq 0) {
                Report-Ok "Namespace '$Namespace'" 'ada di cluster'
                foreach ($sec in @('gateway-jwt', 'gateway-mtls')) {
                    kubectl get secret $sec -n $Namespace 1>$null 2>$null
                    if ($LASTEXITCODE -eq 0) {
                        Report-Ok "Kubernetes Secret '$sec'" "tersedia di namespace $Namespace"
                    } else {
                        Report-Warn "Kubernetes Secret '$sec'" 'belum dibuat; jalankan .\k8s\scripts\create-secrets.ps1'
                    }
                }
            } else {
                Report-Warn "Namespace '$Namespace'" 'belum dibuat; jalankan .\k8s\scripts\deploy.ps1'
            }
        }
    }
}

Write-Host "`n--- Pre-Flight Summary ---" -ForegroundColor Cyan
Write-Host ("OK: {0} | WARN: {1} | FAIL: {2}" -f $okCount, $warnCount, $failCount)
if ($failCount -gt 0) {
    Write-Host 'PREFLIGHT RESULT: NOT READY (perbaiki item [FAIL] terlebih dahulu)' -ForegroundColor Red
    exit 1
}
if ($warnCount -gt 0) {
    Write-Host 'PREFLIGHT RESULT: READY WITH WARNINGS (periksa item [WARN] sebelum demo)' -ForegroundColor Yellow
    exit 0
}
Write-Host 'PREFLIGHT RESULT: READY FOR LIVE DEMO' -ForegroundColor Green
exit 0
