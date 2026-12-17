# TC07 - NetworkPolicy. Expected results:
#   rogue pod (other namespace)          -> storage-primary:50052  BLOCKED
#   rogue pod (other namespace)          -> storage-backup:50053   BLOCKED
#   rogue pod (other namespace)          -> gateway:50051          BLOCKED
#   client pod (label role=client)       -> gateway:50051          ALLOWED
#   client pod (label role=client)       -> storage-primary:50052  BLOCKED
#   client pod (label role=client)       -> storage-backup:50053   BLOCKED
# Requires a CNI that enforces NetworkPolicy. Exit code 0 = all checks as expected.
$ErrorActionPreference = 'Stop'
$ns = 'secure-storage'
$rogueNs = 'np-test'
$results = @()

$clientPod = @"
apiVersion: v1
kind: Pod
metadata:
  name: np-client
  namespace: $ns
  labels:
    secure-storage/role: client
spec:
  restartPolicy: Never
  terminationGracePeriodSeconds: 0
  automountServiceAccountToken: false
  securityContext:
    runAsNonRoot: true
    runAsUser: 10001
    seccompProfile: { type: RuntimeDefault }
  containers:
    - name: probe
      image: busybox:1.36.1
      imagePullPolicy: IfNotPresent
      command: ["sleep", "600"]
      securityContext:
        allowPrivilegeEscalation: false
        readOnlyRootFilesystem: true
        capabilities: { drop: ["ALL"] }
"@
$roguePod = @"
apiVersion: v1
kind: Pod
metadata:
  name: np-rogue
  namespace: $rogueNs
spec:
  restartPolicy: Never
  terminationGracePeriodSeconds: 0
  automountServiceAccountToken: false
  containers:
    - name: probe
      image: busybox:1.36.1
      imagePullPolicy: IfNotPresent
      command: ["sleep", "600"]
"@

function Test-Port($pod, $namespace, $target, $port) {
    # PowerShell 5.1 turns redirected native stderr into terminating errors under Stop.
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        kubectl exec -n $namespace $pod -- nc -z -w 3 $target $port 2>&1 | Out-Null
        return ($LASTEXITCODE -eq 0)
    } finally {
        $ErrorActionPreference = $prevEap
    }
}
function Check($name, $expectOpen, $actualOpen) {
    $ok = ($expectOpen -eq $actualOpen)
    $script:results += $ok
    $tag = if ($ok) { 'PASS' } else { 'FAIL' }
    $exp = if ($expectOpen) { 'ALLOWED' } else { 'BLOCKED' }
    $act = if ($actualOpen) { 'ALLOWED' } else { 'BLOCKED' }
    Write-Output ("[{0}] {1}  expected={2} actual={3}" -f $tag, $name, $exp, $act)
}

try {
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    $nsPhase = (kubectl get namespace $rogueNs -o jsonpath='{.status.phase}' 2>$null)
    $ErrorActionPreference = $prevEap
    if ($nsPhase -eq 'Terminating') {
        kubectl wait --for=delete namespace/$rogueNs --timeout=60s | Out-Null
    }

    kubectl create namespace $rogueNs --dry-run=client -o yaml | kubectl apply -f - | Out-Null
    $clientPod | kubectl apply -f - | Out-Null
    $roguePod | kubectl apply -f - | Out-Null
    kubectl wait --for=condition=Ready pod/np-client -n $ns --timeout=90s | Out-Null
    kubectl wait --for=condition=Ready pod/np-rogue -n $rogueNs --timeout=90s | Out-Null

    Check 'rogue pod -> storage-primary:50052'  $false (Test-Port 'np-rogue' $rogueNs "storage-primary.$ns" 50052)
    Check 'rogue pod -> storage-backup:50053'   $false (Test-Port 'np-rogue' $rogueNs "storage-backup.$ns" 50053)
    Check 'rogue pod -> gateway:50051'          $false (Test-Port 'np-rogue' $rogueNs "gateway.$ns" 50051)
    Check 'client pod -> gateway:50051'         $true  (Test-Port 'np-client' $ns 'gateway' 50051)
    Check 'client pod -> storage-primary:50052' $false (Test-Port 'np-client' $ns 'storage-primary' 50052)
    Check 'client pod -> storage-backup:50053'  $false (Test-Port 'np-client' $ns 'storage-backup' 50053)
} finally {
    kubectl delete pod np-client -n $ns --ignore-not-found --wait=true --timeout=60s | Out-Null
    kubectl delete namespace $rogueNs --ignore-not-found --wait=true --timeout=60s | Out-Null
}

if ($results -contains $false) { Write-Output 'TC07: FAIL'; exit 1 }
Write-Output 'TC07: PASS'
