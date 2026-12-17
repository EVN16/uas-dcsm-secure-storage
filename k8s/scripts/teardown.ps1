# Removes the whole deployment, including PersistentVolumeClaims (all stored files).
param([switch]$Force)
$ErrorActionPreference = 'Stop'
if (-not $Force) {
    $answer = Read-Host "Delete namespace 'secure-storage' and ALL data? (yes/no)"
    if ($answer -ne 'yes') { Write-Host 'Aborted.'; exit 1 }
}
kubectl delete namespace secure-storage --ignore-not-found
