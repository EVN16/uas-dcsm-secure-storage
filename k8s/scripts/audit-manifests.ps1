# Audits k8s manifests, Dockerfiles, and repository files for:
#   (a) absence of plaintext credentials, tokens, passwords, or tracked *.key files
#   (b) absence of cluster-admin / ClusterRole / ClusterRoleBinding grants
#   (c) container securityContext hardening (runAsNonRoot, allowPrivilegeEscalation: false,
#       readOnlyRootFilesystem, capabilities.drop ALL) and resources limits/requests
param(
    [string]$Python = ''
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path

if (-not $Python) {
    $venvPy = Join-Path $root '.venv\Scripts\python.exe'
    $Python = if (Test-Path $venvPy) { $venvPy } else { 'python' }
}

$script:failures = New-Object System.Collections.Generic.List[string]
$script:checks = 0

function Record-Check {
    param([string]$Label, [bool]$Passed, [string]$Detail = '')
    $script:checks++
    if ($Passed) {
        $msg = if ($Detail) { "[PASS] $Label - $Detail" } else { "[PASS] $Label" }
        Write-Host $msg -ForegroundColor Green
    } else {
        $msg = if ($Detail) { "[FAIL] $Label - $Detail" } else { "[FAIL] $Label" }
        Write-Host $msg -ForegroundColor Red
        $script:failures.Add($msg)
    }
}

Write-Host "=== Audit Manifests, Dockerfiles & Repo Security ===" -ForegroundColor Cyan
Write-Host "Repository: $root`n"

$k8sDir = Join-Path $root 'k8s'
$topManifests = Get-ChildItem -Path $k8sDir -Filter '*.yaml' -File | Sort-Object Name
$allK8sYaml = Get-ChildItem -Path $k8sDir -Recurse -File | Where-Object { $_.Extension -in '.yaml', '.yml' } | Sort-Object FullName
$dockerfiles = Get-ChildItem -Path $root -Recurse -File | Where-Object {
    $_.Name -like '*Dockerfile*' -and $_.FullName -notmatch '\\(\.venv|\.git|\.codegraph|\.agent|\.agents|\.skills|\.antigravity|\.gemini|\.claude|\.cursor|\.windsurf)\\'
} | Sort-Object FullName

# (a1) Scan all k8s YAML and Dockerfiles for PEM private keys or high-risk secret patterns.
$pemKeyRegex = '-----BEGIN [A-Z0-9 ]*PRIVATE ' + 'KEY' + '-----'
$privateKeyHits = @()
foreach ($f in ($allK8sYaml + $dockerfiles)) {
    $content = Get-Content -Path $f.FullName -Raw -Encoding UTF8
    if ($content -match $pemKeyRegex) {
        $privateKeyHits += $f.FullName.Substring($root.Length + 1)
    }
}
Record-Check 'No PEM private key blocks in k8s/ or Dockerfiles' ($privateKeyHits.Count -eq 0) $(
    if ($privateKeyHits.Count -eq 0) { "scanned $($allK8sYaml.Count) YAML + $($dockerfiles.Count) Dockerfile(s)" } else { $privateKeyHits -join ', ' }
)

# (a2) Ensure no real Secret manifests exist outside secret.example.yaml, and secret.example.yaml has placeholders only.
$realSecrets = @()
foreach ($f in $allK8sYaml) {
    $rel = $f.FullName.Substring($root.Length + 1).Replace('\', '/')
    $lines = Get-Content -Path $f.FullName -Encoding UTF8 | Where-Object { $_ -notmatch '^\s*#' }
    $hasSecretKind = ($lines | Where-Object { $_ -match '^\s*kind:\s*Secret\s*$' }).Count -gt 0
    if ($hasSecretKind -and $rel -ne 'k8s/secrets/secret.example.yaml') {
        $realSecrets += $rel
    }
}
Record-Check 'No committed Secret YAML outside secret.example.yaml' ($realSecrets.Count -eq 0) $(
    if ($realSecrets.Count -eq 0) { 'only template k8s/secrets/secret.example.yaml defines kind: Secret' } else { $realSecrets -join ', ' }
)

# (a3) Scan Dockerfiles for hardcoded credentials or COPY of *.key / private material.
$dockerfileIssues = @()
foreach ($df in $dockerfiles) {
    $rel = $df.FullName.Substring($root.Length + 1).Replace('\', '/')
    $lines = Get-Content -Path $df.FullName -Encoding UTF8
    $ln = 0
    foreach ($line in $lines) {
        $ln++
        if ($line -match '^\s*#') { continue }
        if ($line -match '^\s*(ENV|ARG)\s+.*(SECRET|PASSWORD|PASSWD|TOKEN|API[_-]?KEY|PRIVATE[_-]?KEY)\s*(=|\s+)\s*\S+') {
            $dockerfileIssues += "${rel}:${ln} inline credential in ENV/ARG"
        }
        if ($line -match '^\s*(COPY|ADD)\s+.*(\.key\b|\.pem\b|certs/)') {
            $dockerfileIssues += "${rel}:${ln} copies key/cert material into image"
        }
    }
}
Record-Check 'Dockerfiles free of hardcoded secrets and copied private keys' ($dockerfileIssues.Count -eq 0) $(
    if ($dockerfileIssues.Count -eq 0) { ($dockerfiles | ForEach-Object { $_.FullName.Substring($root.Length + 1).Replace('\', '/') }) -join ', ' } else { $dockerfileIssues -join '; ' }
)

# (a4) Scan repository for misplaced *.key files and verify Git does not track any *.key/.env/real secrets.
$forbiddenKeyPaths = Get-ChildItem -Path $root -Recurse -File -Include '*.key', '*.pem' | Where-Object {
    $rel = $_.FullName.Substring($root.Length + 1).Replace('\', '/')
    $rel -notmatch '^(\.venv|\.git|\.codegraph|\.agent|\.agents|\.skills|\.antigravity|\.gemini|\.claude|\.cursor|\.windsurf)/' -and $rel -notmatch '^certs/[^/]+\.key$'
}
Record-Check 'No *.key or *.pem files outside local runtime certs/' ($forbiddenKeyPaths.Count -eq 0) $(
    if ($forbiddenKeyPaths.Count -eq 0) { 'clean across k8s/, code, scripts, docs, deliverables' } else { ($forbiddenKeyPaths.FullName -join ', ') }
)

$gitignoreText = if (Test-Path (Join-Path $root '.gitignore')) { Get-Content (Join-Path $root '.gitignore') -Raw } else { '' }
$dockerignoreText = if (Test-Path (Join-Path $root '.dockerignore')) { Get-Content (Join-Path $root '.dockerignore') -Raw } else { '' }
$ignoreProtected = ($gitignoreText -match 'certs/\*\.key') -and ($gitignoreText -match 'k8s/secrets/\*') -and ($dockerignoreText -match 'certs/\*\.key')
Record-Check '.gitignore and .dockerignore block certs/*.key and real K8s secrets' $ignoreProtected

if (Test-Path (Join-Path $root '.git')) {
    $trackedSecrets = git -C $root ls-files | Where-Object {
        $_ -match '\.(key|pem)$' -or $_ -match '(^|/)\.env$' -or ($_ -match '^k8s/secrets/' -and $_ -ne 'k8s/secrets/secret.example.yaml') -or $_ -match '\.secret\.ya?ml$'
    }
    Record-Check 'Git tracks zero *.key, *.pem, .env, or real Secret files' ($trackedSecrets.Count -eq 0) $(
        if ($trackedSecrets.Count -eq 0) { '0 secret files tracked by git' } else { $trackedSecrets -join ', ' }
    )
} else {
    Write-Host '[INFO] .git directory not initialized yet; skipped git ls-files check.' -ForegroundColor Yellow
}

# (b) & (c) Structured YAML audit using Python + PyYAML for exact AST verification.
$pyAuditScript = @'
import re, sys, yaml
from pathlib import Path

root = Path(sys.argv[1])
k8s_dir = root / "k8s"
sensitive_re = re.compile(r"(secret|password|passwd|token|api[_-]?key|private[_-]?key)", re.I)

errors = []
top_docs = []
for p in sorted(k8s_dir.glob("*.yaml")):
    for doc in yaml.safe_load_all(p.read_text(encoding="utf-8")):
        if doc:
            top_docs.append((p.name, doc))

# (a) Plaintext env / ConfigMap / secret.example.yaml placeholders
for fname, doc in top_docs:
    kind = doc.get("kind")
    if kind == "ConfigMap":
        for k in (doc.get("data") or {}):
            if sensitive_re.search(k):
                errors.append(f"{fname}: sensitive key '{k}' in ConfigMap")
    if kind in ("Deployment", "StatefulSet"):
        spec = doc["spec"]["template"]["spec"]
        for c in spec.get("containers", []):
            for env in c.get("env", []):
                if sensitive_re.search(env.get("name", "")):
                    if "value" in env:
                        errors.append(f"{fname}/{c['name']}: inline plaintext env '{env['name']}'")
                    elif "secretKeyRef" not in (env.get("valueFrom") or {}):
                        errors.append(f"{fname}/{c['name']}: '{env['name']}' not sourced from secretKeyRef")

example_path = k8s_dir / "secrets" / "secret.example.yaml"
if example_path.exists():
    for doc in yaml.safe_load_all(example_path.read_text(encoding="utf-8")):
        if doc and doc.get("kind") == "Secret":
            for k, v in (doc.get("stringData") or {}).items():
                if not str(v).startswith("REPLACE_ME"):
                    errors.append(f"secret.example.yaml: key '{k}' is not a REPLACE_ME placeholder")

# (b) RBAC: no ClusterRole, no ClusterRoleBinding, no cluster-admin, no wildcards/secrets
rbac_errors = []
for fname, doc in top_docs:
    kind = doc.get("kind")
    if kind in ("ClusterRole", "ClusterRoleBinding"):
        rbac_errors.append(f"{fname}: disallowed cluster-scoped {kind}")
    if kind == "RoleBinding":
        ref = doc.get("roleRef") or {}
        if ref.get("name") == "cluster-admin" or ref.get("kind") != "Role":
            rbac_errors.append(f"{fname}: invalid roleRef {ref}")
    if kind == "Role":
        for rule in doc.get("rules") or []:
            if "*" in (rule.get("verbs") or []) or "*" in (rule.get("resources") or []):
                rbac_errors.append(f"{fname}: wildcard in Role {doc['metadata']['name']}")
            if "secrets" in (rule.get("resources") or []):
                rbac_errors.append(f"{fname}: Role {doc['metadata']['name']} accesses secrets")

# (c) Workload hardening: runAsNonRoot, allowPrivilegeEscalation: false, readOnlyRootFilesystem, capabilities, resources, secret defaultMode
hardening_errors = []
workloads_checked = 0
containers_checked = 0
for fname, doc in top_docs:
    if doc.get("kind") not in ("Deployment", "StatefulSet"):
        continue
    workloads_checked += 1
    wname = doc["metadata"]["name"]
    spec = doc["spec"]["template"]["spec"]
    pod_ctx = spec.get("securityContext") or {}
    if pod_ctx.get("runAsNonRoot") is not True or not pod_ctx.get("runAsUser"):
        hardening_errors.append(f"{fname}/{wname}: pod missing runAsNonRoot:true or non-zero runAsUser")
    if (pod_ctx.get("seccompProfile") or {}).get("type") != "RuntimeDefault":
        hardening_errors.append(f"{fname}/{wname}: pod missing seccompProfile RuntimeDefault")
    if spec.get("automountServiceAccountToken") is not False:
        hardening_errors.append(f"{fname}/{wname}: automountServiceAccountToken must be false")

    in_root_group = (pod_ctx.get("runAsGroup", 0) == 0) or (0 in (pod_ctx.get("supplementalGroups") or []))
    for vol in spec.get("volumes") or []:
        sec = vol.get("secret")
        if sec and not in_root_group:
            mode = sec.get("defaultMode", 0o644)
            if (mode & 0o004) == 0:
                hardening_errors.append(f"{fname}/{wname}: secret volume '{vol['name']}' mode {oct(mode)} unreadable by non-root")

    for c in spec.get("containers") or []:
        containers_checked += 1
        cname = c["name"]
        cctx = c.get("securityContext") or {}
        if cctx.get("allowPrivilegeEscalation") is not False:
            hardening_errors.append(f"{fname}/{wname}/{cname}: allowPrivilegeEscalation must be false")
        if cctx.get("readOnlyRootFilesystem") is not True:
            hardening_errors.append(f"{fname}/{wname}/{cname}: readOnlyRootFilesystem must be true")
        if cctx.get("privileged"):
            hardening_errors.append(f"{fname}/{wname}/{cname}: privileged must not be true")
        if "ALL" not in ((cctx.get("capabilities") or {}).get("drop") or []):
            hardening_errors.append(f"{fname}/{wname}/{cname}: capabilities.drop must include ALL")
        res = c.get("resources") or {}
        req = res.get("requests") or {}
        lim = res.get("limits") or {}
        if not (req.get("cpu") and req.get("memory") and lim.get("cpu") and lim.get("memory")):
            hardening_errors.append(f"{fname}/{wname}/{cname}: missing resources requests/limits")

print(f"CRED_ERR|{'; '.join(errors)}")
print(f"RBAC_ERR|{'; '.join(rbac_errors)}")
print(f"HARD_ERR|{'; '.join(hardening_errors)}")
print(f"STATS|workloads={workloads_checked}, containers={containers_checked}")
'@

$tmpPy = New-TemporaryFile
try {
    [IO.File]::WriteAllText($tmpPy.FullName, $pyAuditScript, (New-Object Text.UTF8Encoding $false))
    $pyOut = & $Python $tmpPy.FullName $root 2>&1
    if ($LASTEXITCODE -ne 0) {
        Record-Check 'Structured YAML audit (PyYAML)' $false ($pyOut -join ' ')
    } else {
        $credErr = (($pyOut | Where-Object { $_ -like 'CRED_ERR|*' }) -replace '^CRED_ERR\|', '').Trim()
        $rbacErr = (($pyOut | Where-Object { $_ -like 'RBAC_ERR|*' }) -replace '^RBAC_ERR\|', '').Trim()
        $hardErr = (($pyOut | Where-Object { $_ -like 'HARD_ERR|*' }) -replace '^HARD_ERR\|', '').Trim()
        $stats   = (($pyOut | Where-Object { $_ -like 'STATS|*' }) -replace '^STATS\|', '').Trim()

        Record-Check 'No plaintext credentials/tokens/passwords in K8s manifests & templates' ([string]::IsNullOrEmpty($credErr)) $(
            if ([string]::IsNullOrEmpty($credErr)) { 'all sensitive env vars use secretKeyRef; template uses REPLACE_ME' } else { $credErr }
        )
        Record-Check 'No cluster-admin, ClusterRole, ClusterRoleBinding, or wildcard RBAC' ([string]::IsNullOrEmpty($rbacErr)) $(
            if ([string]::IsNullOrEmpty($rbacErr)) { 'namespaced least-privilege Role/RoleBinding only' } else { $rbacErr }
        )
        Record-Check 'All containers enforce runAsNonRoot, allowPrivilegeEscalation:false, readOnlyRootFS, resources' ([string]::IsNullOrEmpty($hardErr)) $(
            if ([string]::IsNullOrEmpty($hardErr)) { $stats } else { $hardErr }
        )
    }
} finally {
    Remove-Item $tmpPy.FullName -Force -ErrorAction SilentlyContinue
}

Write-Host "`n--- Summary ---" -ForegroundColor Cyan
Write-Host ("Total checks: {0}, Failures: {1}" -f $script:checks, $script:failures.Count)
if ($script:failures.Count -gt 0) {
    Write-Host 'AUDIT RESULT: FAIL' -ForegroundColor Red
    exit 1
}
Write-Host 'AUDIT RESULT: PASS' -ForegroundColor Green
exit 0
