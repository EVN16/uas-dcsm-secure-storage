# Live Demo Runner ("Anti-Panik") + Automatic Timestamped Evidence Recorder for UAS DCSM.
# Usage:
#   .\k8s\scripts\demo-runner.ps1                   # interactive menu
#   .\k8s\scripts\demo-runner.ps1 -Step all         # run all steps sequentially
#   .\k8s\scripts\demo-runner.ps1 -Step status      # cluster nodes, pods, services, ingress
#   .\k8s\scripts\demo-runner.ps1 -Step controls    # 5 mandatory cloud security controls
#   .\k8s\scripts\demo-runner.ps1 -Step tests       # manifest audit, TC08 RBAC, TC07 NP, SHA-256 E2E
#   .\k8s\scripts\demo-runner.ps1 -Step incident    # INC-01 drill, detection, recovery, SHA-256 check
#   .\k8s\scripts\demo-runner.ps1 -Step multisite   # >=2 nodes check, pod spread, scope.txt validation
param(
    [ValidateSet('menu', 'all', 'status', 'controls', 'tests', 'incident', 'multisite')]
    [string]$Step = 'menu',
    [string]$Namespace = 'secure-storage',
    [string]$Python = '',
    [int]$LocalPort = 50051
)
$ErrorActionPreference = 'Continue'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

if (-not $Python) {
    $venvPy = Join-Path $root '.venv\Scripts\python.exe'
    $Python = if (Test-Path $venvPy) { $venvPy } else { 'python' }
}

$timestamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$evidenceBase = Join-Path $root 'docs\bukti_uas'
$runDir = Join-Path $evidenceBase "${timestamp}_${Step}"
New-Item -ItemType Directory -Path $runDir -Force | Out-Null

function Write-Section {
    param([string]$Title, [string]$LogFile)
    $banner = "`n====================================================================`n[{0}] {1}`n====================================================================" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Title
    Write-Host $banner -ForegroundColor Cyan
    $banner | Out-File -FilePath $LogFile -Append -Encoding UTF8
}

function Invoke-Logged {
    param([string]$Label, [scriptblock]$Command, [string]$LogFile)
    $hdr = "`n>>> $Label"
    Write-Host $hdr -ForegroundColor Yellow
    $hdr | Out-File -FilePath $LogFile -Append -Encoding UTF8
    try {
        & $Command 2>&1 | Tee-Object -FilePath $LogFile -Append
    } catch {
        $errLine = "[ERROR] $($_.Exception.Message)"
        Write-Host $errLine -ForegroundColor Red
        $errLine | Out-File -FilePath $LogFile -Append -Encoding UTF8
    }
}

function Run-Status {
    $log = Join-Path $runDir '01_status.log'
    Write-Section "STEP STATUS: Bukti >= 3 Komponen Berjalan (Namespace: $Namespace)" $log
    Invoke-Logged 'kubectl get nodes -o wide' { kubectl get nodes -o wide } $log
    Invoke-Logged "kubectl get pods -n $Namespace -o wide" { kubectl get pods -n $Namespace -o wide } $log
    Invoke-Logged "kubectl get deploy,sts,svc,ingress,pvc -n $Namespace -o wide" { kubectl get deploy,sts,svc,ingress,pvc -n $Namespace -o wide } $log
}

function Run-Controls {
    $log = Join-Path $runDir '02_controls.log'
    Write-Section "STEP CONTROLS: 5 Kontrol Keamanan Wajib Kubernetes (Namespace: $Namespace)" $log

    Invoke-Logged 'Kontrol 1 - RBAC (ServiceAccount, Role, RoleBinding tanpa cluster-admin)' {
        kubectl get sa,role,rolebinding -n $Namespace
        Write-Host "`nChecking ClusterRoleBindings referencing namespace '$Namespace':"
        $crbJson = kubectl get clusterrolebindings -o json 2>$null
        if ($LASTEXITCODE -eq 0 -and $crbJson) {
            $crb = $crbJson | ConvertFrom-Json
            $leaks = $crb.items | Where-Object { $_.subjects | Where-Object { $_.namespace -eq $Namespace } }
            if ($leaks) {
                Write-Host "[WARN] Found ClusterRoleBinding for namespace $Namespace" -ForegroundColor Red
                $leaks | ForEach-Object { Write-Host " - $($_.metadata.name) -> $($_.roleRef.name)" }
            } else {
                Write-Host "[PASS] 0 ClusterRoleBinding / cluster-admin grants for namespace '$Namespace'." -ForegroundColor Green
            }
        }
    } $log

    Invoke-Logged 'Kontrol 2 - NetworkPolicy (default-deny + allow-list)' {
        kubectl get networkpolicy -n $Namespace -o wide
    } $log

    Invoke-Logged 'Kontrol 3 - Metadata Kubernetes Secret (nilai secret tidak ditampilkan)' {
        kubectl get secrets -n $Namespace
        kubectl describe secret gateway-jwt gateway-mtls -n $Namespace
    } $log

    Invoke-Logged 'Kontrol 4 - Pod Security Admission & securityContext Hardening' {
        kubectl get namespace $Namespace --show-labels
        kubectl get pods -n $Namespace -o custom-columns="POD:.metadata.name,SA:.spec.serviceAccountName,NONROOT:.spec.securityContext.runAsNonRoot,UID:.spec.securityContext.runAsUser,FSGROUP:.spec.securityContext.fsGroup,RO_ROOTFS:.spec.containers[*].securityContext.readOnlyRootFilesystem,NO_PRIVESC:.spec.containers[*].securityContext.allowPrivilegeEscalation"
    } $log

    Invoke-Logged 'Kontrol 5 - Audit Log JSON Terstruktur & Cluster Events' {
        Write-Host '--- Gateway Audit JSON (last 15 entries) ---'
        kubectl logs -n $Namespace deploy/gateway -c audit-tail --tail=15
        Write-Host "`n--- Cluster Events (last 15 entries) ---"
        kubectl get events -n $Namespace --sort-by=.lastTimestamp | Select-Object -Last 15
    } $log
}

function Run-Tests {
    $log = Join-Path $runDir '03_tests.log'
    Write-Section 'STEP TESTS: Audit Manifest, TC08 RBAC, TC07 NetworkPolicy & Verifikasi SHA-256' $log

    Invoke-Logged '1. Audit Manifest & Kredensial (audit-manifests.ps1)' {
        & (Join-Path $PSScriptRoot 'audit-manifests.ps1') -Python $Python
    } $log

    Invoke-Logged '2. Uji RBAC Least Privilege (test-tc08-rbac.ps1)' {
        & (Join-Path $PSScriptRoot 'test-tc08-rbac.ps1')
    } $log

    Invoke-Logged '3. Uji NetworkPolicy Allow/Deny (test-tc07-networkpolicy.ps1)' {
        & (Join-Path $PSScriptRoot 'test-tc07-networkpolicy.ps1')
    } $log

    Invoke-Logged '4. Verifikasi End-to-End Upload/Download & Integritas SHA-256 di Cluster' {
        $pf = $null
        $tmpDir = Join-Path ([IO.Path]::GetTempPath()) ("demo-sha256-" + [guid]::NewGuid().ToString('N'))
        New-Item -ItemType Directory -Path $tmpDir -Force | Out-Null
        Push-Location $root
        try {
            $b64 = kubectl get secret gateway-jwt -n $Namespace -o jsonpath='{.data.JWT_SECRET}'
            if (-not $b64) { throw "Secret gateway-jwt tidak ditemukan di namespace $Namespace" }
            $env:JWT_SECRET = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b64))
            $env:JWT_TOKEN = (& $Python -m scripts.generate_token evan).Trim()
            $env:GATEWAY_ADDRESS = "localhost:$LocalPort"

            $pf = Start-Process kubectl -ArgumentList "port-forward -n $Namespace svc/gateway ${LocalPort}:50051" -PassThru -WindowStyle Hidden
            Start-Sleep -Seconds 4

            $fname = "demo_verify_$(Get-Date -Format 'yyyyMMddHHmmss').txt"
            $srcFile = Join-Path $tmpDir $fname
            $dstFile = Join-Path $tmpDir "dl_$fname"
            Set-Content -Path $srcFile -Value "UAS DCSM integrity payload $(Get-Date -Format 'o')" -Encoding UTF8
            $expectedHash = (Get-FileHash -Path $srcFile -Algorithm SHA256).Hash

            Write-Host "Uploading $fname (SHA-256: $expectedHash)..."
            & $Python -m client.client upload $srcFile CONFIDENTIAL --user evan

            Write-Host "Downloading $fname back via mTLS Gateway..."
            & $Python -m client.client download $fname $dstFile --user evan

            $actualHash = (Get-FileHash -Path $dstFile -Algorithm SHA256).Hash
            Write-Host "Expected SHA-256 : $expectedHash"
            Write-Host "Actual SHA-256   : $actualHash"
            if ($expectedHash -eq $actualHash) {
                Write-Host '[PASS] SHA-256 upload/download roundtrip di cluster IDENTIK.' -ForegroundColor Green
            } else {
                Write-Host '[FAIL] SHA-256 tidak cocok!' -ForegroundColor Red
            }

            Write-Host "`nVerifying file presence on storage-primary-0 and storage-backup-0:"
            kubectl exec -n $Namespace storage-primary-0 -- ls -la "/app/data/primary/files/$fname"
            kubectl exec -n $Namespace storage-backup-0  -- ls -la "/app/data/backup/files/$fname"
        } finally {
            if ($pf -and -not $pf.HasExited) { Stop-Process -Id $pf.Id -Force }
            Remove-Item Env:JWT_SECRET, Env:JWT_TOKEN, Env:GATEWAY_ADDRESS -ErrorAction SilentlyContinue
            Remove-Item -Recurse -Force $tmpDir -ErrorAction SilentlyContinue
            Pop-Location
        }
    } $log
}

function Run-Incident {
    $log = Join-Path $runDir '04_incident.log'
    Write-Section 'STEP INCIDENT: Simulasi Insiden INC-01, Deteksi Log/Event, Pemulihan & Verifikasi SHA-256' $log

    Invoke-Logged 'Menjalankan incident-drill.ps1 (T0 -> T1 -> T2 -> T3)' {
        & (Join-Path $PSScriptRoot 'incident-drill.ps1') -Namespace $Namespace -Python $Python -LocalPort $LocalPort
    } $log

    Invoke-Logged 'Snapshot status pod & audit JSON pasca-pemulihan' {
        kubectl get pods -n $Namespace -o wide
        kubectl logs -n $Namespace deploy/gateway -c audit-tail --tail=10
    } $log
}

function Run-Multisite {
    $log = Join-Path $runDir '05_multisite.log'
    Write-Section 'STEP MULTISITE: Bukti Cluster >= 2 Node, Sebaran Pod & Validasi scope.txt' $log

    Invoke-Logged '1. Daftar Node Cluster (kubectl get nodes -o wide)' {
        kubectl get nodes -o wide
        $nodeCount = @(kubectl get nodes --no-headers 2>$null | Where-Object { $_.Trim() -ne '' }).Count
        if ($nodeCount -ge 2) {
            Write-Host "[PASS] Cluster memiliki $nodeCount node (>= 2 node)." -ForegroundColor Green
        } else {
            Write-Host "[INFO] Cluster saat ini memiliki $nodeCount node (single-node; bonus multisite membutuhkan >= 2 node berbeda mesin)." -ForegroundColor Yellow
        }
    } $log

    Invoke-Logged '2. Sebaran Pod Lintas Node' {
        kubectl get pods -n $Namespace -o custom-columns="POD:.metadata.name,STATUS:.status.phase,NODE:.spec.nodeName,POD_IP:.status.podIP"
        $distinctNodes = @(
            kubectl get pods -n $Namespace -o custom-columns=NODE:.spec.nodeName --no-headers 2>$null |
                ForEach-Object { $_.Trim() } |
                Where-Object { $_ -ne '' -and $_ -ne '<none>' } |
                Select-Object -Unique
        )
        Write-Output ("Distinct nodes hosting workloads: {0} ({1})" -f $distinctNodes.Count, ($distinctNodes -join ', '))
    } $log

    Invoke-Logged '3. Uji NetworkPolicy Lintas Node (jika >= 2 node)' {
        $nodeCount = @(kubectl get nodes --no-headers 2>$null | Where-Object { $_.Trim() -ne '' }).Count
        if ($nodeCount -ge 2) {
            & (Join-Path $PSScriptRoot 'test-tc07-networkpolicy.ps1')
        } else {
            Write-Host '[SKIP] Hanya 1 node aktif; jalankan ulang di cluster >= 2 node untuk bukti lintas-node.' -ForegroundColor Yellow
        }
    } $log

    Invoke-Logged '4. Validasi Keberadaan & Kelengkapan scope.txt' {
        $scopePath = Join-Path $root 'scope.txt'
        if (-not (Test-Path $scopePath)) {
            Write-Host '[FAIL] scope.txt tidak ditemukan di root repositori!' -ForegroundColor Red
        } else {
            $scopeText = Get-Content -Path $scopePath -Raw -Encoding UTF8
            $unfilled = ([regex]::Matches($scopeText, '<ISI[^>]*>')).Count
            Write-Host "[OK] scope.txt ditemukan ($scopePath)." -ForegroundColor Green
            if ($unfilled -gt 0) {
                Write-Host "[WARN] Masih terdapat $unfilled placeholder <ISI...> di scope.txt yang perlu dilengkapi dengan IP/topologi lab aktual." -ForegroundColor Yellow
            } else {
                Write-Host '[PASS] Seluruh field scope.txt telah terisi lengkap.' -ForegroundColor Green
            }
        }
    } $log
}

function Invoke-StepName([string]$Name) {
    switch ($Name) {
        'status'    { Run-Status }
        'controls'  { Run-Controls }
        'tests'     { Run-Tests }
        'incident'  { Run-Incident }
        'multisite' { Run-Multisite }
        'all' {
            Run-Status
            Run-Controls
            Run-Tests
            Run-Incident
            Run-Multisite
        }
    }
}

Write-Host "Evidence log directory: $runDir" -ForegroundColor Gray

if ($Step -eq 'menu') {
    while ($true) {
        Write-Host "`n=== UAS DCSM Live Demo Runner (Namespace: $Namespace) ===" -ForegroundColor Cyan
        Write-Host '  [1] status     - Nodes, Pods (>=3 komponen), Services, Ingress'
        Write-Host '  [2] controls   - 5 Kontrol Keamanan Wajib (RBAC, NP, Secret, Hardening, Audit)'
        Write-Host '  [3] tests      - Audit Manifest, TC08 RBAC, TC07 NetworkPolicy, SHA-256 E2E'
        Write-Host '  [4] incident   - Simulasi Insiden INC-01 + Deteksi + Pemulihan + SHA-256'
        Write-Host '  [5] multisite  - Bukti >=2 Node, Sebaran Pod, Validasi scope.txt'
        Write-Host '  [6] all        - Jalankan semua langkah (1 -> 5)'
        Write-Host '  [7] preflight  - Jalankan preflight-check.ps1'
        Write-Host '  [0] exit       - Keluar'
        $choice = Read-Host 'Pilih langkah demo (0-7)'
        switch ($choice.Trim()) {
            '1' { Run-Status }
            '2' { Run-Controls }
            '3' { Run-Tests }
            '4' { Run-Incident }
            '5' { Run-Multisite }
            '6' { Invoke-StepName 'all' }
            '7' {
                $pfLog = Join-Path $runDir '00_preflight.log'
                Invoke-Logged 'preflight-check.ps1' { & (Join-Path $PSScriptRoot 'preflight-check.ps1') -Namespace $Namespace } $pfLog
            }
            '0' { break }
            default { Write-Host 'Pilihan tidak dikenal. Masukkan angka 0-7.' -ForegroundColor Yellow }
        }
        if ($choice.Trim() -eq '0') { break }
    }
} else {
    Invoke-StepName $Step
}

Write-Host "`nSeluruh output demo tersimpan di: $runDir" -ForegroundColor Green
