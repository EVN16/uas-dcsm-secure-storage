# TC08 - RBAC least privilege. Uses impersonation, so the caller needs the `impersonate`
# permission (a cluster admin on a lab cluster). Exit code 0 = all checks as expected.
$ErrorActionPreference = 'Stop'
$ns = 'secure-storage'
$results = @()

function Check($subject, $verb, $resource, $expect) {
    $as = "system:serviceaccount:${ns}:$subject"
    $out = kubectl auth can-i $verb $resource -n $ns --as=$as 2>$null
    $actual = ($out -eq 'yes')
    $ok = ($actual -eq $expect)
    $script:results += $ok
    $tag = if ($ok) { 'PASS' } else { 'FAIL' }
    Write-Host ("[{0}] {1}: {2} {3}  expected={4} actual={5}" -f $tag, $subject, $verb, $resource, $expect, $actual)
}

# Component identities: no secrets, no pods, no mutation; only their own ConfigMap.
foreach ($sa in 'gateway', 'storage-primary', 'storage-backup') {
    Check $sa 'get'    'secrets'      $false
    Check $sa 'list'   'pods'         $false
    Check $sa 'create' 'pods'         $false
    Check $sa 'delete' 'statefulsets' $false
    Check $sa 'get'    "configmap/$sa-config" $true
}
Check 'gateway'         'get' 'configmap/storage-primary-config' $false
Check 'storage-primary' 'get' 'configmap/gateway-config'         $false

# Auditor: read-only visibility, nothing else.
Check 'auditor' 'get'    'pods/log' $true
Check 'auditor' 'list'   'events'   $true
Check 'auditor' 'get'    'secrets'  $false
Check 'auditor' 'delete' 'pods'     $false

# No cluster-wide grants may reference our service accounts.
$crb = kubectl get clusterrolebindings -o json | ConvertFrom-Json
$leaks = $crb.items | Where-Object {
    $_.subjects | Where-Object { $_.kind -eq 'ServiceAccount' -and $_.namespace -eq $ns }
}
$noLeak = -not $leaks
$results += $noLeak
Write-Host ("[{0}] no ClusterRoleBinding references namespace {1}" -f $(if ($noLeak) { 'PASS' } else { 'FAIL' }), $ns)

if ($results -contains $false) { Write-Host 'TC08: FAIL'; exit 1 }
Write-Host 'TC08: PASS'
