# Incident drill INC-01: replication failure (storage-backup stops) interrupts write availability.
# Phases: baseline -> trigger (T0) -> detect (T1) -> recover (T2) -> verify (T3).
# Mirrors docs/RUNBOOK_INSIDEN.md.
param(
    [string]$Namespace = 'secure-storage',
    [string]$Python = '',
    [int]$LocalPort = 50051
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

if (-not $Python) {
    $venvPy = Join-Path $root '.venv\Scripts\python.exe'
    $Python = if (Test-Path $venvPy) { $venvPy } else { 'python' }
}

Push-Location $root

function Step($m) { Write-Host ("`n[{0}] {1}" -f (Get-Date -Format 'yyyy-MM-ddTHH:mm:ssK'), $m) -ForegroundColor Cyan }
function Run-Client {
    param([string[]]$ClientArgs)
    $out = & $Python -m client.client @ClientArgs 2>&1 | Out-String
    return $out
}

$pf = $null
$tmp = Join-Path ([IO.Path]::GetTempPath()) ("inc01-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
    $b64 = kubectl get secret gateway-jwt -n $Namespace -o jsonpath='{.data.JWT_SECRET}'
    $env:JWT_SECRET = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b64))
    $env:JWT_TOKEN = (& $Python -m scripts.generate_token evan).Trim()
    $env:GATEWAY_ADDRESS = "localhost:$LocalPort"

    $pf = Start-Process kubectl -ArgumentList "port-forward -n $Namespace svc/gateway ${LocalPort}:50051" -PassThru -WindowStyle Hidden
    Start-Sleep -Seconds 4

    $stamp = Get-Date -Format 'yyyyMMddHHmmss'
    $before = Join-Path $tmp "inc_before_$stamp.txt"
    $during = Join-Path $tmp "inc_during_$stamp.txt"
    Set-Content $before "baseline payload $stamp"
    Set-Content $during "payload during outage $stamp"
    $origHash = (Get-FileHash $before -Algorithm SHA256).Hash

    Step "BASELINE: upload with both nodes healthy (SHA-256 original: $origHash)"
    Write-Host (Run-Client @('upload', $before, 'CONFIDENTIAL', '--user', 'evan'))

    Step 'T0 TRIGGER: stop storage-backup (scale to 0)'
    $t0 = Get-Date
    kubectl scale statefulset/storage-backup -n $Namespace --replicas=0
    kubectl wait --for=delete pod/storage-backup-0 -n $Namespace --timeout=90s | Out-Null

    Step 'IMPACT: upload during outage (expected to fail, primary rolls back)'
    Write-Host (Run-Client @('upload', $during, 'CONFIDENTIAL', '--user', 'evan'))

    Step 'T1 DETECT: ERROR entries in gateway audit JSON & cluster events'
    kubectl logs -n $Namespace deploy/gateway -c audit-tail --since=5m | Select-String '"result": "ERROR"' | Select-Object -Last 5
    $t1 = Get-Date
    $detectedAfter = [int]($t1 - $t0).TotalSeconds
    Write-Host ("T1 Detection Time (T1 - T0): {0}s (at {1})" -f $detectedAfter, ($t1.ToString('yyyy-MM-ddTHH:mm:ssK')))
    kubectl get events -n $Namespace --sort-by=.lastTimestamp | Select-Object -Last 10

    Step 'T2 RECOVER: scale storage-backup back to 1 (per runbook INC-01)'
    $t2 = Get-Date
    kubectl scale statefulset/storage-backup -n $Namespace --replicas=1
    kubectl rollout status statefulset/storage-backup -n $Namespace --timeout=180s

    Step 'T3 VERIFY: write restored and baseline file SHA-256 valid'
    Write-Host (Run-Client @('upload', $during, 'CONFIDENTIAL', '--user', 'evan'))
    $back = Join-Path $tmp 'restored.txt'
    Write-Host (Run-Client @('download', (Split-Path $before -Leaf), $back, '--user', 'evan'))
    $restoredHash = (Get-FileHash $back -Algorithm SHA256).Hash
    $t3 = Get-Date
    $mttr = [int]($t3 - $t0).TotalSeconds

    Write-Host "Original SHA-256 : $origHash"
    Write-Host "Restored SHA-256 : $restoredHash"
    Write-Host ("Timeline Summary : T0={0} | T1=+{1}s | T2=+{2}s | T3(MTTR)=+{3}s" -f `
        ($t0.ToString('HH:mm:ss')), $detectedAfter, [int]($t2 - $t0).TotalSeconds, $mttr)

    if ($restoredHash -eq $origHash) {
        Write-Host 'SHA-256 of restored file matches the original: PASS' -ForegroundColor Green
    } else {
        Write-Host 'SHA-256 mismatch: FAIL' -ForegroundColor Red
        exit 1
    }
} finally {
    if ($pf -and -not $pf.HasExited) { Stop-Process -Id $pf.Id -Force }
    Remove-Item Env:JWT_SECRET, Env:JWT_TOKEN, Env:GATEWAY_ADDRESS -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    Pop-Location
}
