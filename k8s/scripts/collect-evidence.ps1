# Collects cluster evidence (multisite bonus + incident reports) into docs/bukti_uas/<timestamp>_snapshot/.
# Output is plain text; Secret contents are never collected.
$ErrorActionPreference = 'Continue'
$ns = 'secure-storage'
$root = Resolve-Path (Join-Path $PSScriptRoot '..\..')
$dir = Join-Path $root ("docs\bukti_uas\" + (Get-Date -Format 'yyyyMMdd-HHmmss') + '_snapshot')
New-Item -ItemType Directory -Path $dir -Force | Out-Null

$captures = [ordered]@{
    'nodes.txt'               = 'kubectl get nodes -o wide'
    'pods.txt'                = "kubectl get pods -n $ns -o wide"
    'workloads.txt'           = "kubectl get deploy,sts,svc,pvc -n $ns -o wide"
    'networkpolicies.txt'     = "kubectl get networkpolicy -n $ns"
    'rbac.txt'                = "kubectl get sa,role,rolebinding -n $ns"
    'events.txt'              = "kubectl get events -n $ns --sort-by=.lastTimestamp"
    'gateway-audit.jsonl.txt' = "kubectl logs -n $ns deploy/gateway -c audit-tail"
    'gateway-log.txt'         = "kubectl logs -n $ns deploy/gateway -c gateway"
    'primary-log.txt'         = "kubectl logs -n $ns sts/storage-primary"
    'backup-log.txt'          = "kubectl logs -n $ns sts/storage-backup"
}
foreach ($name in $captures.Keys) {
    Write-Host "==> $name"
    "# $($captures[$name])`n" | Out-File (Join-Path $dir $name) -Encoding utf8
    Invoke-Expression $captures[$name] 2>&1 | Out-File (Join-Path $dir $name) -Encoding utf8 -Append
}
Write-Host "Evidence saved to $dir"
