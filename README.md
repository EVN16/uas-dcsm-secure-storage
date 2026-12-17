# Secure Distributed File Storage System pada Kubernetes

Proyek Ujian Akhir Semester (UAS) mata kuliah **Distributed Computing Security Model (1604C49G — 3 SKS)**, Universitas Surabaya. Proyek ini melanjutkan sistem *Secure Distributed File Storage System* dari tahap UTS (Docker Compose satu mesin) menjadi layanan yang berjalan secara aman dan operasional (*secure in operation*) di atas kluster Kubernetes, lengkap dengan kontrol keamanan cloud-native, pengujian otomatis, logging terstruktur, dan prosedur respons insiden.

## Identitas Proyek

| Atribut | Keterangan |
| :--- | :--- |
| Mata Kuliah | Distributed Computing Security Model (1604C49G) — 3 SKS |
| Kelas Paralel (KP) / Kelompok | A / H-1 |
| Penyusun / NRP | Evan Anggie / 160421015 |
| Program Studi / Fakultas | Teknik Informatika / Fakultas Teknik, Universitas Surabaya |
| Platform Kluster Aktual | Minikube v1.37.0 (driver Docker, WSL2) + Calico CNI (Single-Node) |
| Status Bonus Multisite | Tidak diklaim (berjalan pada 1 node lokal) |

## Cakupan & Kontinuitas dengan UTS

Logika keamanan dan penyimpanan inti hasil UTS pada direktori `gateway/` dan `storage/` dipertahankan tanpa perubahan semantik, termasuk kedua `Dockerfile`:

- **Mutual TLS (mTLS) dua arah** dengan validasi sertifikat klien (`require_client_auth=True`) dan Subject Alternative Names (SAN) untuk nama service internal kluster.
- **Autentikasi JWT *fail-closed*** dengan penolakan otomatis apabila tanda tangan tidak valid.
- **Otorisasi RBAC dan Bell-LaPadula** (*No Read Up / No Write Down*) berdasarkan level klasifikasi dokumen.
- **Verifikasi integritas SHA-256** pada proses staging unggahan, replikasi, dan unduhan; ketidaksesuaian hash memicu `DATA_LOSS` secara *fail-closed* tanpa failover ke salinan backup.
- **Replikasi sinkron Primary ke Backup** dengan *rollback* lokal otomatis apabila Backup tidak tersedia (`UNAVAILABLE`).
- ***Read failover* terbatas** ke Backup hanya saat node Primary mengalami gangguan ketersediaan (`UNAVAILABLE`).

## Arsitektur Sistem & Spesifikasi Kluster

Sistem terdiri dari 3 komponen layanan aktif di dalam namespace `secure-storage` (Pod Security Admission: `enforce=restricted`, `audit=restricted`, `warn=restricted`), ditambah 1 `ServiceAccount` khusus auditor:

| Komponen | Workload Kubernetes | Service & Port | ServiceAccount | Penyimpanan & Image |
| :--- | :--- | :--- | :--- | :--- |
| API Gateway | `Deployment/gateway` (container `gateway` + sidecar `audit-tail`) | `ClusterIP` `50051/TCP` | `gateway` | `emptyDir` (`/app/logs`, `/tmp`); `secure-storage/gateway:uas`, `busybox:1.36.1` |
| Storage Primary | `StatefulSet/storage-primary` | `ClusterIP` `50052/TCP` | `storage-primary` | PVC `data-storage-primary-0` (`1Gi`, `RWO`); `secure-storage/storage:uas` |
| Storage Backup | `StatefulSet/storage-backup` | `ClusterIP` `50053/TCP` | `storage-backup` | PVC `data-storage-backup-0` (`1Gi`, `RWO`); `secure-storage/storage:uas` |
| Auditor | — | — | `auditor` | Akses read-only `pods/log` dan `events` (tanpa akses `Secret`) |

**Lingkungan Uji Aktual:**
- Kubernetes: Minikube `v1.37.0` (`containerd://2.3.4`, `Debian GNU/Linux 12 (bookworm)`, IP node `192.168.49.2`)
- Runtime: Docker Engine `v29.10.1` (driver Docker di atas WSL2)
- CNI Plugin: Calico (`--cni=calico`) untuk penegakan nyata `NetworkPolicy`
- CIDR Lab: Node `192.168.49.0/24`, Pod `10.244.0.0/16`, Service `10.96.0.0/12` (seluruh layanan bertipe `ClusterIP`, 0 port dibuka ke jaringan kampus atau publik)
- Jumlah manifest: 35 resource dari 10 berkas YAML buatan sendiri di direktori `k8s/` (valid terhadap skema Kubernetes v1.37)

## 5 Kontrol Keamanan Cloud-Native

1. **RBAC *Least Privilege*:** Empat `ServiceAccount` khusus (`gateway`, `storage-primary`, `storage-backup`, `auditor`) dengan `automountServiceAccountToken: false`. Setiap akun hanya memiliki `Role` dan `RoleBinding` lingkup namespace `secure-storage` dengan `resourceNames` spesifik. Tidak terdapat `ClusterRole`, `ClusterRoleBinding`/`cluster-admin`, wildcard `*`, maupun akses ke `Secret`.
2. **Segmentasi Jaringan (`NetworkPolicy`):** Delapan kebijakan di `k8s/40-networkpolicies.yaml` menerapkan `default-deny-all` ditambah *allow-list* minimal: DNS (`UDP/TCP 53` ke `kube-dns`), akses klien sah ke `gateway:50051`, `gateway` ke `storage-primary:50052` dan `storage-backup:50053` (*read failover*), serta `storage-primary` ke `storage-backup:50053` (replikasi). Akses langsung dari pod liar maupun pod client ke node storage diblokir oleh Calico.
3. **Manajemen `Secret` & Kredensial:** Empat `Secret` bertipe `Opaque` (`gateway-jwt`, `gateway-mtls`, `storage-primary-mtls`, `storage-backup-mtls`) dibuat saat deployment tanpa disimpan di repositori Git. `JWT_SECRET` disuntikkan melalui `secretKeyRef`, dan volume sertifikat di-mount *read-only* dengan `defaultMode: 0444`.
4. **Hardening `securityContext` & PSA `restricted`:** Seluruh 4 container berjalan dengan `runAsNonRoot: true`, `runAsUser: 10001`, `fsGroup: 10001`, `allowPrivilegeEscalation: false`, `readOnlyRootFilesystem: true`, `capabilities.drop: ["ALL"]`, `seccompProfile: RuntimeDefault`, serta penetapan `resources.requests` dan `resources.limits`.
5. **Observability & Audit Logging Terstruktur:** Layanan gateway menulis log JSONL (`/app/logs/audit.jsonl`) yang memuat field `timestamp`, `username`, `action`, `resource`, `classification`, `result` (`ALLOW`/`DENY`/`ERROR`), dan `reason` (opsional). Sidecar `audit-tail` mengalirkan log tersebut secara real-time ke stdout dan dikorelasikan dengan `kubectl get events -n secure-storage`.

## Struktur Repositori Source Code

Repositori Git hanya menyimpan kode sumber, manifest Kubernetes, skrip otomasi/uji, dan konfigurasi. Berkas deliverable non-kode (dokumen PDF, video demo, slide presentasi, dan arsip log runtime) dikelola terpisah di paket pengumpulan LMS dan penyimpanan dokumentasi tim.

```text
.
├── client/                  # Python CLI client (mTLS + JWT)
├── gateway/                 # API Gateway gRPC, autentikasi, BLP, audit JSONL, Dockerfile
├── storage/                 # Storage Primary/Backup, replikasi, SHA-256, Dockerfile
├── proto/                   # Definisi storage.proto & kode stub gRPC hasil generate
├── certs/                   # Sertifikat publik (*.crt); file private key (*.key) diabaikan Git
├── data/                    # Placeholder direktori runtime primary & backup (.gitkeep)
├── logs/                    # Placeholder direktori audit log lokal (.gitkeep)
├── scripts/
│   ├── generate_certs.py    # Generator sertifikat CA, server (dengan SAN kluster), dan client
│   ├── generate_proto.py    # Generator kode gRPC dari proto/storage.proto
│   ├── generate_token.py    # Generator token JWT untuk pengujian CLI
│   ├── generate_uas_pptx.py # Generator slide presentasi D5
│   └── package-submission.ps1 # Pengemas arsip ZIP final LMS beserta filter keamanan
├── tests/
│   ├── conftest.py
│   ├── test_k8s_manifests.py # Uji statik keamanan & kepatuhan manifest YAML
│   └── test_system.py       # Uji fungsional & keamanan sistem (TC01–TC06)
├── k8s/
│   ├── 00-namespace.yaml
│   ├── 10-serviceaccounts.yaml
│   ├── 11-rbac.yaml
│   ├── 20-configmaps.yaml
│   ├── 30-storage-backup.yaml
│   ├── 31-storage-primary.yaml
│   ├── 32-gateway.yaml
│   ├── 40-networkpolicies.yaml
│   ├── optional/ingress.yaml
│   ├── secrets/secret.example.yaml
│   └── scripts/             # Skrip build, deploy, preflight, audit, uji TC07–TC08, drill & demo
├── .dockerignore
├── .env.example
├── .gitignore
├── docker-compose.yml
├── pytest.ini
├── README.md
├── requirements.txt
├── requirements-dev.txt
└── scope.txt                # Batasan ruang lingkup & topologi jaringan lab
```

## Prasyarat

- **Sistem operasi & terminal:** Windows dengan Windows PowerShell 5.1 (atau PowerShell 7).
- **Docker Desktop** dengan backend WSL 2 aktif (status *Engine running*).
- **`kubectl`** dan **`minikube`** (atau kluster Kubernetes lain yang mendukung penegakan `NetworkPolicy`, seperti Calico atau Cilium). Hindari CNI bawaan yang tidak memfilter `NetworkPolicy` (seperti `kindnet` atau CNI default Docker Desktop).
- **Python 3.11+** dengan virtual environment (`.venv`) berisi paket dari `requirements.txt` dan `requirements-dev.txt`.

## Cara Menjalankan Ulang dari Awal

Seluruh perintah berikut dijalankan dari direktori root proyek.

### 1. Siapkan Virtual Environment & Sertifikat mTLS Lokal

Lewati langkah pembuatan `.venv` atau sertifikat jika keduanya sudah tersedia secara lokal. Karena berkas kunci privat (`*.key`) tidak disertakan di repositori Git, jalankan `generate_certs.py` setelah melakukan clone baru:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
.\.venv\Scripts\python.exe scripts/generate_certs.py
```

### 2. Jalankan Pengujian Lokal & Audit Manifest

```powershell
# Uji baseline UTS (TC01–TC05) dan validasi statik manifest YAML (TC09)
.\.venv\Scripts\python.exe -B -m pytest -v tests/test_k8s_manifests.py tests/test_system.py -k "not tc06"

# Uji kesiapan deployment Docker Compose (TC06, batas < 180 detik)
.\.venv\Scripts\python.exe -B -m pytest -v tests/test_system.py -k tc06

# Audit keamanan manifest YAML, Dockerfile, RBAC, dan kebersihan kredensial repo
.\k8s\scripts\audit-manifests.ps1
```

### 3. Nyalakan Kluster Kubernetes dengan Calico CNI

```powershell
minikube start --driver=docker --cni=calico
kubectl get nodes -o wide
```

### 4. Build Image, Deploy & Pre-Flight Check

Jangan menjalankan `create-secrets.ps1` sebelum namespace dibuat; skrip `deploy.ps1` sudah otomatis membuat namespace `secure-storage` lalu memanggil `create-secrets.ps1` dan menerapkan seluruh manifest YAML:

```powershell
.\k8s\scripts\build-images.ps1 -Load minikube   # sesuaikan: minikube | kind | none
.\k8s\scripts\deploy.ps1
.\k8s\scripts\preflight-check.ps1
```

Pastikan keluaran `preflight-check.ps1` menunjukkan status `READY FOR LIVE DEMO` dengan Calico terdeteksi.

### 5. Jalankan Verifikasi Kluster & Simulasi Insiden (`INC-01`)

Jalankan seluruh tahapan demo secara berurutan (status pod, 5 kontrol keamanan, uji `TC07`–`TC09` + roundtrip SHA-256, drill insiden `INC-01`, dan pemeriksaan node multisite):

```powershell
.\k8s\scripts\demo-runner.ps1 -Step all
```

Untuk menjalankan per tahap atau skrip satuan:

```powershell
.\k8s\scripts\demo-runner.ps1 -Step status
.\k8s\scripts\demo-runner.ps1 -Step controls
.\k8s\scripts\demo-runner.ps1 -Step tests
.\k8s\scripts\demo-runner.ps1 -Step incident
.\k8s\scripts\demo-runner.ps1 -Step multisite

# Atau panggil skrip pengujian secara langsung
.\k8s\scripts\test-tc08-rbac.ps1
.\k8s\scripts\test-tc07-networkpolicy.ps1
.\k8s\scripts\incident-drill.ps1
.\k8s\scripts\collect-evidence.ps1
```

Seluruh log bukti otomatis disimpan ke `docs/bukti_uas/` sesuai timestamp eksekusi.

### 6. Akses Manual Gateway & Pemantauan Log

```powershell
# Buka jalur lokal menuju Service/gateway
kubectl port-forward -n secure-storage svc/gateway 50051:50051

# Pantau audit log JSON terstruktur dari sidecar audit-tail
kubectl logs -n secure-storage deploy/gateway -c audit-tail

# Pantau Kubernetes events pada namespace
kubectl get events -n secure-storage --sort-by=.lastTimestamp
```

### 7. Membersihkan Kluster & Mengemas Arsip Final LMS

```powershell
# Hapus seluruh resource namespace secure-storage jika pengujian sudah selesai
.\k8s\scripts\teardown.ps1

# Kemas arsip ZIP final UAS (membutuhkan file D1, D3, D4, dan D5 di folder deliverables/)
.\scripts\package-submission.ps1 -KP A -Kelompok H-1 -Strict
```

## Catatan Operasional & Solusi Kendala Umum

- **Resolusi DNS gRPC (`GRPC_DNS_RESOLVER: "native"`):** Pada kluster IPv4-only, resolver default gRPC Python (`c-ares`) dapat memicu *timeout* 3 detik saat mencari record `AAAA` untuk nama pendek service. Nilai `GRPC_DNS_RESOLVER: "native"` telah ditetapkan pada `gateway-config` dan `storage-primary-config` di `k8s/20-configmaps.yaml` (menurunkan latensi koneksi dari sekitar `3011 ms` menjadi `4–38 ms`).
- **Hak akses volume `Secret` non-root (`defaultMode: 0444`):** Kubernetes tidak menerapkan `fsGroup` pada volume `Secret`. Mode `0444` memastikan container UID `10001` dapat membaca sertifikat mTLS tanpa error izin akses.
- **Rotasi `JWT_SECRET`:** Apabila `create-secrets.ps1` atau `deploy.ps1` dijalankan ulang pada kluster yang sudah berjalan, lakukan restart pod gateway agar kunci JWT terbaru dimuat dan menghindari error `Invalid JWT signature.`:
  ```powershell
  kubectl rollout restart deployment/gateway -n secure-storage
  kubectl rollout status deployment/gateway -n secure-storage
  ```

## Ringkasan Hasil Pengujian (`TC01`–`TC10`)

Pengujian langsung dijalankan pada kluster Minikube `v1.37.0` + Calico CNI (`preflight-check.ps1`: 11 OK, 0 WARN, 0 FAIL):

| ID | Skenario Pengujian | Metode / Skrip | Hasil Utama | Status |
| :--- | :--- | :--- | :--- | :--- |
| TC01 | Upload & replikasi sinkron + SHA-256 | `tests/test_system.py` & uji E2E kluster | Hash file 65 B (`4D5B35...59EF9`) identik di Primary dan Backup | PASS |
| TC02 | Penolakan Bell-LaPadula (*No Read Up*) | `tests/test_system.py` | Akses di atas clearance ditolak dan tercatat `DENY` di audit JSON | PASS |
| TC03 | Deteksi tampering SHA-256 | `tests/test_system.py` | Mismatch memicu `DATA_LOSS` *fail-closed* tanpa failover ke Backup | PASS |
| TC04 | Penolakan handshake mTLS tanpa cert sah | `tests/test_system.py` | Koneksi klien tanpa sertifikat valid ditolak | PASS |
| TC05 | *Read failover* saat Primary mati | `tests/test_system.py` | Pembacaan beralih ke Backup (mode *degraded read-only*) | PASS |
| TC06 | Kesiapan deployment Docker Compose (<180s) | `pytest -k tc06` | Build dan roundtrip E2E selesai dalam `16,06 detik` | PASS |
| TC07 | Isolasi `NetworkPolicy` (Calico) | `test-tc07-networkpolicy.ps1` | 6/6 probe sesuai (`rogue` diblokir semua; `client` hanya ke `gateway:50051`) | PASS |
| TC08 | RBAC *least privilege* | `test-tc08-rbac.ps1` | 22/22 asersi sesuai (0 akses `secrets`, 0 `ClusterRoleBinding`) | PASS |
| TC09 | Audit manifest, Secret & hardening YAML | `test_k8s_manifests.py` & `audit-manifests.ps1` | 16/16 `pytest`, 9/9 audit manifest, 35/35 skema YAML v1.37 valid | PASS |
| TC10 | Simulasi insiden `INC-01` & pemulihan | `incident-drill.ps1` | Terdeteksi (`MTTD=+34s`), pulih (`MTTR=+41s`), SHA-256 baseline cocok | PASS |

**Metrik Drill Insiden `INC-01` (Penghentian `storage-backup`):**
- Pemicu (`T0`): `kubectl scale statefulset/storage-backup --replicas=0` (upload saat outage gagal `UNAVAILABLE` dan di-rollback oleh Primary).
- Deteksi (`T1`): `+34 detik` (entri audit JSON `result: "ERROR"` berkorelasi dengan event `SuccessfulDelete` dan `Killing pod/storage-backup-0`).
- Pemulihan & Verifikasi (`T2`–`T3`): `MTTR = +41 detik`; upload baru berhasil direplikasi dan hash SHA-256 file baseline (`58E71F6683438E4028A611FD6F0DD1BCFEB9AB93E5262C4E7A7AEB559594D4D4`) tetap identik.

## Daftar Deliverables UAS

Seluruh berkas berikut dikemas dalam arsip `UAS_DCSM_A_H-1.zip` untuk pengumpulan LMS (selain akses repositori Git yang tetap dibuka selama masa penilaian):

- **D1 — Design & Security Document:** Dokumen PDF maksimal 8 halaman (arsitektur Kubernetes, sequence diagram, 5 kontrol keamanan, threat model STRIDE, ringkasan hasil uji, dan AI Disclosure).
- **D2 — Source Code, YAML & README:** Kode sumber aplikasi, manifest Kubernetes `k8s/*.yaml`, skrip build/deploy/uji, dan panduan ini.
- **D3 — Incident Response Report:** Dokumen PDF maksimal 6 halaman (timeline `T0`–`T3`, bukti log audit & cluster events, analisis dampak CIA, runbook `INC-01`, dan rekomendasi).
- **D4 — Video Demo:** Video MP4 maksimal 10 menit berisi demo langsung di kluster.
- **D5 — Slide Presentasi:** Berkas PPTX atau PDF berjumlah 8–12 slide.
