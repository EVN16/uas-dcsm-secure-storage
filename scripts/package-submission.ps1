# Packages the final UAS DCSM submission ZIP into ..\_SUBMISSION_FINAL\UAS_DCSM_<KP>_<Kelompok>.zip.
# Checks D1-D5 + scope.txt completeness and strictly blocks secrets, private keys, and runtime/junk files.
# Usage:
#   .\scripts\package-submission.ps1 -KP H -Kelompok H-1
#   .\scripts\package-submission.ps1 -KP H -Kelompok H-1 -DryRun
#   .\scripts\package-submission.ps1 -KP H -Kelompok H-1 -Strict
param(
    [Parameter(Mandatory = $true)][string]$KP,
    [Parameter(Mandatory = $true)][string]$Kelompok,
    [switch]$DryRun,
    [switch]$Strict
)
$ErrorActionPreference = 'Stop'

$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$parentDir = Split-Path -Path $root -Parent
$outDir = Join-Path $parentDir '_SUBMISSION_FINAL'

$safeKP = ($KP.Trim() -replace '[^A-Za-z0-9_-]', '_')
$safeKelompok = ($Kelompok.Trim() -replace '[^A-Za-z0-9_-]', '_')
$zipName = "UAS_DCSM_${safeKP}_${safeKelompok}.zip"
$zipPath = Join-Path $outDir $zipName

Write-Host "=== Pengemasan Arsip Final UAS DCSM ===" -ForegroundColor Cyan
Write-Host "Sumber proyek : $root"
Write-Host "Target arsip  : $zipPath"
if ($DryRun) { Write-Host "Mode          : DRY-RUN (tidak menulis file ZIP)" -ForegroundColor Yellow }

# 1. Deliverables Completeness Audit
$deliverableChecks = New-Object System.Collections.Generic.List[object]

function Add-DeliverableStatus {
    param([string]$Code, [string]$Name, [bool]$Ready, [string]$Detail)
    $deliverableChecks.Add([pscustomobject]@{
        Code   = $Code
        Name   = $Name
        Status = $(if ($Ready) { 'READY' } else { 'MISSING' })
        Detail = $Detail
    })
}

# D1 PDF
$d1Dir = Join-Path $root 'deliverables\D1_Design_Security_Document'
$d1Pdf = Get-ChildItem -Path $d1Dir -Filter '*.pdf' -File -ErrorAction SilentlyContinue | Select-Object -First 1
$d1Draft = Test-Path (Join-Path $d1Dir 'DRAFT_D1_DESIGN_SECURITY.md')
Add-DeliverableStatus 'D1' 'Design & Security Document (PDF <=8 hal)' ($null -ne $d1Pdf) $(
    if ($d1Pdf) { $d1Pdf.Name }
    elseif ($d1Draft) { 'PDF belum diekspor (draf tersedia: DRAFT_D1_DESIGN_SECURITY.md)' }
    else { 'PDF dan draf tidak ditemukan' }
)

# D2 Source + k8s YAML + README
$d2Required = @(
    'README.md',
    'gateway\server.py', 'storage\server.py', 'client\client.py', 'proto\storage.proto',
    'k8s\00-namespace.yaml', 'k8s\10-serviceaccounts.yaml', 'k8s\11-rbac.yaml',
    'k8s\20-configmaps.yaml', 'k8s\30-storage-backup.yaml', 'k8s\31-storage-primary.yaml',
    'k8s\32-gateway.yaml', 'k8s\40-networkpolicies.yaml', 'k8s\secrets\secret.example.yaml'
)
$d2Missing = @($d2Required | Where-Object { -not (Test-Path (Join-Path $root $_)) })
Add-DeliverableStatus 'D2' 'Source Code + k8s/*.yaml + README.md' ($d2Missing.Count -eq 0) $(
    if ($d2Missing.Count -eq 0) { "lengkap ($($d2Required.Count)/$($d2Required.Count) berkas inti)" }
    else { "kurang: $($d2Missing -join ', ')" }
)

# D3 PDF
$d3Dir = Join-Path $root 'deliverables\D3_Incident_Response_Report'
$d3Pdf = Get-ChildItem -Path $d3Dir -Filter '*.pdf' -File -ErrorAction SilentlyContinue | Select-Object -First 1
$d3Draft = Test-Path (Join-Path $d3Dir 'DRAFT_D3_INCIDENT_RESPONSE.md')
Add-DeliverableStatus 'D3' 'Incident Response Report (PDF <=6 hal)' ($null -ne $d3Pdf) $(
    if ($d3Pdf) { $d3Pdf.Name }
    elseif ($d3Draft) { 'PDF belum diekspor (draf tersedia: DRAFT_D3_INCIDENT_RESPONSE.md)' }
    else { 'PDF dan draf tidak ditemukan' }
)

# D4 Video MP4
$d4Dir = Join-Path $root 'deliverables\D4_Video_Demo'
$d4Mp4 = Get-ChildItem -Path $d4Dir -Filter '*.mp4' -File -ErrorAction SilentlyContinue | Select-Object -First 1
$d4Script = Test-Path (Join-Path $d4Dir 'SCRIPT_DEMO_MAX_10_MENIT.md')
Add-DeliverableStatus 'D4' 'Video Demo (MP4 <=10 menit)' ($null -ne $d4Mp4) $(
    if ($d4Mp4) { $d4Mp4.Name }
    elseif ($d4Script) { 'MP4 belum direkam (naskah 9 menit tersedia: SCRIPT_DEMO_MAX_10_MENIT.md)' }
    else { 'MP4 dan naskah tidak ditemukan' }
)

# D5 Slides (UAS PPTX or PDF)
$d5Dir = Join-Path $root 'deliverables\D5_Slides'
$d5UasPptx = Join-Path $d5Dir 'D5_Slides_UAS.pptx'
$d5UasPdf = Join-Path $d5Dir 'D5_Slides_UAS.pdf'
$d5Ready = (Test-Path $d5UasPptx) -or (Test-Path $d5UasPdf)
$d5Detail = if (Test-Path $d5UasPptx) { 'D5_Slides_UAS.pptx (10 slide)' } elseif (Test-Path $d5UasPdf) { 'D5_Slides_UAS.pdf' } else { 'Belum ada D5_Slides_UAS.pptx/.pdf' }
Add-DeliverableStatus 'D5' 'Slide Presentasi (PPTX/PDF 8-12 slide)' $d5Ready $d5Detail

# scope.txt
$scopePath = Join-Path $root 'scope.txt'
$scopeExists = Test-Path $scopePath
$scopeNote = 'tidak ditemukan'
if ($scopeExists) {
    $unfilledScope = ([regex]::Matches((Get-Content $scopePath -Raw -Encoding UTF8), '<ISI[^>]*>')).Count
    $scopeNote = if ($unfilledScope -gt 0) { "ada (masih terdapat $unfilledScope placeholder <ISI> untuk IP/topologi lab)" } else { 'terisi lengkap' }
}
Add-DeliverableStatus 'SCOPE' 'Batasan Jaringan Lab (scope.txt)' $scopeExists $scopeNote

Write-Host "`n--- Status Kelengkapan Deliverables ---" -ForegroundColor Cyan
foreach ($item in $deliverableChecks) {
    $color = if ($item.Status -eq 'READY') { 'Green' } else { 'Yellow' }
    Write-Host ("[{0,-7}] {1,-5} | {2,-40} | {3}" -f $item.Status, $item.Code, $item.Name, $item.Detail) -ForegroundColor $color
}

$missingExports = @($deliverableChecks | Where-Object { $_.Status -ne 'READY' })

# 2. Filter files and block all secrets, private keys, virtualenvs, caches, and runtime payloads
function Test-IsBlockedPath {
    param([string]$RelUnixPath)

    $blockedDirRegex = '(^|/)(\.venv|venv|ENV|__pycache__|\.git|\.codegraph|\.agent|\.agents|\.skills|\.antigravity|\.gemini|\.claude|\.cursor|\.windsurf|\.pytest_cache|\.idea|\.vscode|htmlcov|build|dist)/'
    if ($RelUnixPath -match $blockedDirRegex) { return 'blocked directory (venv/cache/git/IDE)' }

    if ($RelUnixPath -match '(^|/)(plan_.*\.md|task\.md|implementation_plan\.md|walkthrough\.md|codegraph_explore\.json|output\.txt)$') {
        return 'blocked scratchpad/temporary file'
    }

    if ($RelUnixPath -match '\.(key|pem|pyc|pyo|tmp|temp)$') { return 'blocked private key or temp/bytecode file' }
    if ($RelUnixPath -match '(^|/)\.env$' -or $RelUnixPath -match '\.secret\.ya?ml$') { return 'blocked secret/env file' }
    if ($RelUnixPath -match '(^|/)(Thumbs\.db|\.DS_Store|\.coverage)$') { return 'blocked OS/coverage artifact' }

    if ($RelUnixPath -match '^k8s/secrets/' -and $RelUnixPath -ne 'k8s/secrets/secret.example.yaml') {
        return 'blocked real Kubernetes Secret file'
    }
    if ($RelUnixPath -match '^data/[^/]+/files/' -and $RelUnixPath -notmatch '/\.gitkeep$') {
        return 'blocked runtime storage payload (data/*/files/*)'
    }
    if ($RelUnixPath -match '^data/[^/]+/\.staging/' -and $RelUnixPath -notmatch '/\.gitkeep$') {
        return 'blocked runtime staging artifact'
    }
    if ($RelUnixPath -match '^data/[^/]+/metadata\.json$') {
        return 'blocked runtime metadata.json'
    }
    if ($RelUnixPath -match '^logs/.*\.jsonl$') {
        return 'blocked runtime audit log (logs/*.jsonl)'
    }
    return $null
}

$includedFiles = New-Object System.Collections.Generic.List[object]
$blockedSummary = @{}
$blockedCount = 0
$pemKeyRegex = '-----BEGIN [A-Z0-9 ]*PRIVATE ' + 'KEY' + '-----'

Get-ChildItem -Path $root -Recurse -File -Force | ForEach-Object {
    $relUnix = $_.FullName.Substring($root.Length + 1).Replace('\', '/')
    $reason = Test-IsBlockedPath $relUnix
    if ($reason) {
        $blockedCount++
        if (-not $blockedSummary.ContainsKey($reason)) { $blockedSummary[$reason] = 0 }
        $blockedSummary[$reason]++
    } else {
        # Guard against accidentally packaging inline private key blocks in text files.
        if ($_.Extension -in '.yaml', '.yml', '.ps1', '.py', '.json', '.env', '.txt') {
            $raw = Get-Content -Path $_.FullName -Raw -Encoding UTF8 -ErrorAction SilentlyContinue
            if ($raw -and $raw -match $pemKeyRegex) {
                throw "SECURITY ABORT: private key material detected inside '$relUnix'!"
            }
        }
        $includedFiles.Add([pscustomobject]@{
            FullName = $_.FullName
            RelPath  = $relUnix
        })
    }
}

Write-Host "`n--- Ringkasan Filter Keamanan & Kebersihan Arsip ---" -ForegroundColor Cyan
Write-Host ("Berkas lolos pengemasan : {0}" -f $includedFiles.Count) -ForegroundColor Green
Write-Host ("Berkas diblokir         : {0}" -f $blockedCount) -ForegroundColor Gray
foreach ($k in ($blockedSummary.Keys | Sort-Object)) {
    Write-Host ("  - {0}: {1} berkas diblokir" -f $k, $blockedSummary[$k]) -ForegroundColor DarkGray
}

if ($Strict -and $missingExports.Count -gt 0) {
    Write-Host "`n[STRICT FAIL] Masih ada deliverable ekspor yang belum tersedia:" -ForegroundColor Red
    $missingExports | ForEach-Object { Write-Host ("  - {0}: {1}" -f $_.Code, $_.Detail) -ForegroundColor Red }
    exit 1
}

if ($DryRun) {
    Write-Host "`n[DRY-RUN OK] Simulasi pengemasan selesai. Tidak ada file ZIP ditulis dan 0 file rahasia lolos filter." -ForegroundColor Green
    if ($missingExports.Count -gt 0) {
        Write-Host "File ekspor yang masih perlu dilengkapi sebelum pengumpulan final:" -ForegroundColor Yellow
        $missingExports | ForEach-Object { Write-Host ("  * {0} - {1}" -f $_.Code, $_.Detail) -ForegroundColor Yellow }
    }
    exit 0
}

# 3. Build ZIP archive and verify zero blocked entries inside the resulting archive
New-Item -ItemType Directory -Path $outDir -Force | Out-Null
if (Test-Path $zipPath) { Remove-Item -Path $zipPath -Force }

Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

$zip = [System.IO.Compression.ZipFile]::Open($zipPath, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($f in $includedFiles) {
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile(
            $zip, $f.FullName, $f.RelPath, [System.IO.Compression.CompressionLevel]::Optimal
        ) | Out-Null
    }
} finally {
    $zip.Dispose()
}

# Post-creation security verification of ZIP entries
$verifyZip = [System.IO.Compression.ZipFile]::OpenRead($zipPath)
try {
    $leaked = @()
    foreach ($entry in $verifyZip.Entries) {
        $checkReason = Test-IsBlockedPath $entry.FullName
        if ($checkReason) { $leaked += "$($entry.FullName) ($checkReason)" }
    }
    if ($leaked.Count -gt 0) {
        throw "VERIFICATION FAILED: blocked files leaked into ZIP: $($leaked -join ', ')"
    }
    $entryCount = $verifyZip.Entries.Count
} finally {
    $verifyZip.Dispose()
}

$sizeMB = [math]::Round((Get-Item $zipPath).Length / 1MB, 2)
Write-Host "`n[SUCCESS] Arsip final dibuat: $zipPath ($entryCount berkas, $sizeMB MB)" -ForegroundColor Green
if ($missingExports.Count -gt 0) {
    Write-Host "Pengingat: ekspor berikut masih berstatus MISSING dan perlu dilengkapi lalu kemas ulang:" -ForegroundColor Yellow
    $missingExports | ForEach-Object { Write-Host ("  * {0} - {1}" -f $_.Code, $_.Detail) -ForegroundColor Yellow }
}
exit 0
