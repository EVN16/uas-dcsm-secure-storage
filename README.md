# Secure Distributed File Storage System

Sistem penyimpanan file terdistribusi yang aman (*Secure Distributed File Storage System*) berbasis microservices yang mengimplementasikan arsitektur keamanan tingkat lanjut: **Mutual TLS (mTLS)**, **JWT Authentication**, **Role-Based Access Control (RBAC)**, **Mandatory Access Control (Bell-LaPadula)**, **SHA-256 Integrity Verification**, **Synchronous Primary–Backup Replication**, **Automatic Read Failover**, dan **Docker Compose Deployment**.

Proyek ini dibangun berdasarkan spesifikasi tunggal pada [TAHAP_1_ARSITEKTUR_SECURE_STORAGE.md](docs/TAHAP_1_ARSITEKTUR_SECURE_STORAGE.md).

> **UAS (Kubernetes):** sistem UTS yang sama kini di-deploy ke Kubernetes dengan kontrol keamanan kelas cloud. Lihat [bagian 11–15](#11-arsitektur-uas-di-kubernetes) dan [docs/ARSITEKTUR_KUBERNETES_UAS.md](docs/ARSITEKTUR_KUBERNETES_UAS.md). Logika penyimpanan UTS tidak diubah.
>
> **Identitas UAS:** KP **A** | Kelompok **H-1** | Penyusun / Anggota: **Evan Anggie (`160421015`, Kelompok H-1)**

---

## 1. Arsitektur Sistem

```text
                          gRPC + mTLS + JWT
┌────────────────┐      ────────────────────────►
│   Python CLI   │
│     Client     │
└───────┬────────┘
        │
        ▼
┌────────────────────────────────────┐
│             API GATEWAY            │
│             (Port 50051)           │
│  - mTLS Enforcement (X.509)        │
│  - JWT Signature & Expiry Check    │
│  - RBAC (user vs admin)            │
│  - Bell-LaPadula (No Read Up)      │
│  - List Metadata Filtering         │
│  - Thread-Safe JSONL Audit Logger  │
│  - Read Failover Handler           │
└──────────────┬─────────────────────┘
               │ internal gRPC
               │
      ┌────────┴─────────┐
      ▼                  ▼
┌───────────────┐   ┌───────────────┐
│    PRIMARY    │   │    BACKUP     │
│    STORAGE    │──►│    STORAGE    │
│  (Port 50052) │   │  (Port 50053) │
│               │   │               │
│ - Local Store │   │ - Replica     │
│ - metadata    │   │ - metadata    │
│ - SHA-256     │   │ - SHA-256     │
└──────┬────────┘   └──────┬────────┘
       │                   │
       ▼                   ▼
 data/primary/       data/backup/
```

### Prinsip Utama
1. **Gateway sebagai Security Enforcement Point**: Klien *hanya* dapat berkomunikasi dengan API Gateway. Klien tidak diizinkan mengakses storage secara langsung pada sistem final.
2. **Satu Codebase Storage**: Primary dan Backup menggunakan source code yang sama di modul `storage/`, dibedakan hanya melalui environment variable (`NODE_ROLE=primary` vs `NODE_ROLE=backup`).
3. **Synchronous Replication**: Operasi upload baru dinyatakan sukses setelah replika diakui (ACK) oleh node Backup. Jika replikasi gagal, Primary melakukan rollback otomatis.
4. **Fail-Closed Integrity**: Perubahan byte file secara manual di storage memicu error `DATA_LOSS` dan file tidak dikirim ke klien. Failover **tidak** dipicu saat tampering terdeteksi (membuktikan proteksi integritas).

---

## 2. Struktur Direktori

```text
UASDCSM/
├── client/
│   ├── __init__.py
│   ├── client.py             # CLI Client (Upload, Download, List, Delete, Ping)
│   └── config.py             # Konfigurasi endpoint dan port aman (59070-59072)
├── gateway/
│   ├── __init__.py
│   ├── server.py             # API Gateway, mTLS, routing, failover
│   ├── auth.py               # Otentikasi JWT dan demo user
│   ├── security.py           # RBAC & Bell-LaPadula MAC
│   ├── audit.py              # Thread-safe JSONL audit logger
│   └── Dockerfile            # Dockerfile Gateway
├── storage/
│   ├── __init__.py
│   ├── server.py             # Storage gRPC server (Primary/Backup)
│   ├── storage_manager.py    # File I/O, SHA-256, path traversal defense
│   ├── replication.py        # Klien replikasi synchronous ke Backup
│   └── Dockerfile            # Dockerfile Storage
├── proto/
│   ├── storage.proto         # Definisi interface Protocol Buffers
│   ├── storage_pb2.py        # Kompilasi message Python
│   └── storage_pb2_grpc.py   # Kompilasi gRPC service stub
├── certs/                    # Sertifikat publik X.509 mTLS (*.crt; *.key dibuat saat runtime)
├── data/
│   ├── primary/              # Direktori runtime files/ & .staging/ Primary
│   └── backup/               # Direktori runtime files/ & .staging/ Backup
├── logs/                     # Direktori runtime audit.jsonl
├── scripts/
│   ├── generate_proto.py     # Skrip kompilasi Protobuf
│   ├── generate_certs.py     # Skrip generator sertifikat mTLS + SAN DNS kluster
│   ├── generate_token.py     # Generator token JWT untuk pengujian
│   ├── generate_uas_pptx.py  # Generator otomatis deck 10 slide D5_Slides_UAS.pptx
│   └── package-submission.ps1# Pengemas arsip final ZIP (anti bocor rahasia)
├── tests/
│   ├── conftest.py           # Fixture environment, port aman 59070-59072 & sertifikat
│   ├── test_system.py        # Pengujian otomatis TC-01 s.d. TC-06
│   └── test_k8s_manifests.py # Pemeriksaan statik manifest, securityContext & SAN (TC09)
├── k8s/                      # Manifest Kubernetes UAS + skrip otomasi (lihat k8s/README.md)
│   ├── 00..40-*.yaml         # Namespace, SA, RBAC, ConfigMap, Workload, NetworkPolicy
│   ├── secrets/              # secret.example.yaml (template, tanpa kredensial)
│   ├── optional/             # ingress.yaml (SSL passthrough)
│   └── scripts/              # preflight-check, demo-runner, audit-manifests, deploy, uji, drill
├── deliverables/             # Paket deliverables UAS D1-D5
│   ├── D1_Design_Security_Document/  # D1_Design_Security_Document.pdf (<= 8 hal) & DRAFT_D1_DESIGN_SECURITY.md
│   ├── D3_Incident_Response_Report/  # D3_Incident_Response_Report.pdf (<= 6 hal) & DRAFT_D3_INCIDENT_RESPONSE.md
│   ├── D4_Video_Demo/                # DEMO.mp4 (video demo <= 10 menit)
│   └── D5_Slides/                    # D5_Slides_UAS.pptx (10 slide) & OUTLINE_SLIDE_8_12.md
├── docs/                     # Dokumentasi teknis inti & bukti kluster
│   ├── ARSITEKTUR_KUBERNETES_UAS.md         # Desain arsitektur & threat model Kubernetes UAS
│   ├── TAHAP_1_ARSITEKTUR_SECURE_STORAGE.md # Spesifikasi arsitektur dasar UTS
│   ├── MATRIKS_UJI_TC01_TC10.md             # Matriks pengujian TC01-TC10 (ID, Langkah, Ekspektasi)
│   ├── RUNBOOK_INSIDEN.md                   # Runbook tanggap insiden INC-01..INC-03
│   └── bukti_uas/                           # Bukti log kluster ber-timestamp (demo-runner & collect-evidence)
├── scope.txt                 # Batas jaringan lab formal (bonus multisite)
├── docker-compose.yml        # Orchestration cluster 3 service (baseline UTS)
├── pytest.ini
├── requirements.txt
├── requirements-dev.txt      # + PyYAML & kubernetes-validate untuk uji manifest
├── .env.example
├── .gitignore
├── .dockerignore
└── README.md
```

---

## 3. Prasyarat & Instalasi

### Prasyarat
- Python 3.11+
- Docker Desktop (opsional untuk deployment kontainer)

### Langkah Instalasi
1. Clone atau buka direktori proyek:
   ```bash
   cd secure-storage   # atau path direktori proyek Anda
   ```
2. Buat virtual environment dan aktifkan:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
3. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
4. Generate Protocol Buffers:
   ```powershell
   python scripts/generate_proto.py
   ```
5. Generate Sertifikat mTLS:
   ```powershell
   python scripts/generate_certs.py
   ```

---

## 4. Model Keamanan

### Model User Demo
| Pengguna | Role | Clearance | Hak Baca (Download/List) | Hak Tulis (Upload) | Hak Hapus (Delete) |
|---|---|---|---|---|---|
| `alice` | `user` | `PUBLIC` | `PUBLIC` | `PUBLIC`, `CONFIDENTIAL`, `SECRET` | File milik sendiri |
| `evan` | `user` | `CONFIDENTIAL` | `PUBLIC`, `CONFIDENTIAL` | `CONFIDENTIAL`, `SECRET` | File milik sendiri |
| `charlie` | `user` | `SECRET` | `PUBLIC`, `CONFIDENTIAL`, `SECRET` | `SECRET` | File milik sendiri |
| `admin` | `admin` | `SECRET` | Seluruh klasifikasi | `SECRET` | File siapa pun |

### Aturan Bell-LaPadula (MAC)
- **Simple Security Property (No Read Up)**: Clearance subjek adalah *plafon baca (read ceiling)*. Subjek dilarang membaca (*download/list*) objek dengan klasifikasi lebih tinggi (`PUBLIC (1) < CONFIDENTIAL (2) < SECRET (3)`). Contoh: Alice (`PUBLIC`) dilarang membaca file `CONFIDENTIAL` atau `SECRET`.
- ***-Property (No Write Down)**: Clearance subjek adalah *dasar tulis (write floor)*. Subjek dilarang menulis/mengunggah file dengan klasifikasi lebih rendah dari clearance miliknya. Contoh: Charlie (`SECRET`) dilarang mengunggah file berkategori `PUBLIC` atau `CONFIDENTIAL` untuk mencegah kebocoran informasi dari level tinggi ke level rendah. Evan (`CONFIDENTIAL`) dilarang mengunggah file berkategori `PUBLIC`.

---

## 5. Menjalankan Sistem Secara Lokal

Buka 3 terminal terpisah:

### Terminal 1 — Backup Storage (Port 50053)
```powershell
$env:NODE_ROLE="backup"
$env:STORAGE_PORT="50053"
.\.venv\Scripts\python -m storage.server
```

### Terminal 2 — Primary Storage (Port 50052)
```powershell
$env:NODE_ROLE="primary"
$env:STORAGE_PORT="50052"
$env:BACKUP_ADDRESS="localhost:50053"
.\.venv\Scripts\python -m storage.server
```

### Terminal 3 — API Gateway (Port 50051)
```powershell
# Set JWT secret terlebih dahulu (wajib, fail-closed jika tidak diset)
$env:JWT_SECRET="ganti_dengan_secret_aman_anda"
$env:GATEWAY_PORT="50051"
$env:PRIMARY_ADDRESS="localhost:50052"
$env:BACKUP_ADDRESS="localhost:50053"
.\.venv\Scripts\python -m gateway.server
```

---

## 6. Penggunaan Client CLI

Client menggunakan koneksi aman **mTLS** ke Gateway (`localhost:50051`) dan memerlukan **JWT** terotentikasi. Sesuai perbaikan keamanan (F03), klien tidak melakukan auto-minting JWT; token diterbitkan secara terpisah oleh operator atau identitas tepercaya.

### Penerbitan Token (Operator / Auth Utility)
Token JWT harus diterbitkan menggunakan secret yang sama dengan yang diset pada Gateway:
```powershell
# Pastikan JWT_SECRET sama dengan yang diset pada Gateway
$env:JWT_SECRET="ganti_dengan_secret_aman_anda"

# Terbitkan token untuk Evan (CONFIDENTIAL)
$env:JWT_TOKEN = (python -m scripts.generate_token evan)

# Atau untuk Alice (PUBLIC)
$env:JWT_TOKEN = (python -m scripts.generate_token alice)
```
*(Token juga dapat diteruskan langsung ke CLI menggunakan opsi `--token <TOKEN>`)*.

### A. Ping Gateway
Ping tidak memerlukan autentikasi JWT:
```powershell
python -m client.client ping
```

### B. Upload File
```powershell
# Evan (CONFIDENTIAL) mengunggah dokumen rahasia
$env:JWT_TOKEN = (python -m scripts.generate_token evan)
python -m client.client upload sample.txt CONFIDENTIAL --user evan
```

### C. List File
```powershell
# Alice (PUBLIC) hanya melihat file berkategori PUBLIC
$env:JWT_TOKEN = (python -m scripts.generate_token alice)
python -m client.client list --user alice

# Evan (CONFIDENTIAL) melihat PUBLIC dan CONFIDENTIAL
$env:JWT_TOKEN = (python -m scripts.generate_token evan)
python -m client.client list --user evan

# Charlie (SECRET) melihat seluruh file
$env:JWT_TOKEN = (python -m scripts.generate_token charlie)
python -m client.client list --user charlie
```

### D. Download File
```powershell
# Evan berhasil mengunduh file miliknya
$env:JWT_TOKEN = (python -m scripts.generate_token evan)
python -m client.client download sample.txt downloaded.txt --user evan

# Alice mencoba mengunduh file CONFIDENTIAL (Ditolak: Bell-LaPadula: No Read Up)
$env:JWT_TOKEN = (python -m scripts.generate_token alice)
python -m client.client download sample.txt alice_out.txt --user alice
```

### E. Delete File
```powershell
# Alice mencoba menghapus file Evan (Ditolak oleh RBAC)
$env:JWT_TOKEN = (python -m scripts.generate_token alice)
python -m client.client delete sample.txt --user alice

# Evan menghapus filenya sendiri (Berhasil)
$env:JWT_TOKEN = (python -m scripts.generate_token evan)
python -m client.client delete sample.txt --user evan

# Admin dapat menghapus file siapa pun
$env:JWT_TOKEN = (python -m scripts.generate_token admin)
python -m client.client delete sample.txt --user admin
```

---

## 7. Menjalankan dengan Docker Compose

### Jalankan Cluster
```bash
docker compose up --build -d
```

Periksa kontainer yang aktif:
```bash
docker compose ps
```

Periksa log cluster:
```bash
docker compose logs -f
```

### Demonstrasi Failover Kontainer (TC-05)
1. Upload file melalui klien:
   ```powershell
   python -m client.client upload test.txt CONFIDENTIAL --user evan
   ```
2. Hentikan kontainer Primary:
   ```bash
   docker compose stop primary
   ```
3. Unduh file melalui Gateway (Gateway otomatis membaca dari Backup):
   ```powershell
   python -m client.client download test.txt recovered.txt --user evan
   ```
4. Nyalakan kembali Primary:
   ```bash
   docker compose start primary
   ```

### Hentikan Cluster
```bash
docker compose down
```

---

## 8. Menjalankan Automated Tests (TC-01 s.d. TC-06)

> 📖 **Matriks Pengujian Lengkap**: Untuk langkah pengujian dan ekspektasi hasil setiap test case (`TC01`–`TC10`), silakan baca [MATRIKS_UJI_TC01_TC10.md](docs/MATRIKS_UJI_TC01_TC10.md).

Jalankan seluruh test suite menggunakan `pytest`:

```powershell
.\.venv\Scripts\pytest -v tests/test_system.py
```

### Hasil Test Case Wajib:
| Test Case | Deskripsi | Status |
|---|---|---|
| **TC-01** | Valid Upload & Synchronous Replication (Primary & Backup sinkron, audit ALLOW) | **PASSED** |
| **TC-02** | Bell-LaPadula Denial (Alice `PUBLIC` ditolak download `SECRET`, audit DENY) | **PASSED** |
| **TC-03** | SHA-256 Integrity Tampering Detection (DATA_LOSS returned, failover diblokir) | **PASSED** |
| **TC-04** | mTLS Rejection (Client tanpa cert atau cert untrusted ditolak pada handshake) | **PASSED** |
| **TC-05** | Primary Failover (Primary crash, download & list tetap sukses dari Backup) | **PASSED** |
| **TC-06** | Docker Deployment Readiness (Sistem ready dalam 9.00 detik, batas < 180s) | **PASSED** |

Jalankan seluruh pengujian sistem (6 test):
```powershell
.\.venv\Scripts\pytest -v tests/
```

---

## 9. Lokasi Penyimpanan Data & Audit Log

- **Primary Data**: `data/primary/files/` dan `data/primary/metadata.json`
- **Backup Data**: `data/backup/files/` dan `data/backup/metadata.json`
- **Audit Log**: `logs/audit.jsonl` (format JSON Lines)
  Contoh entri audit log:
  ```json
  {"timestamp": "2026-09-21T14:28:21.538730+00:00", "username": "charlie", "action": "UPLOAD", "resource": "classified_file.txt", "classification": "SECRET", "result": "ALLOW"}
  {"timestamp": "2026-09-21T14:28:21.907407+00:00", "username": "alice", "action": "DOWNLOAD", "resource": "classified_file.txt", "classification": "SECRET", "result": "DENY", "reason": "Bell-LaPadula: No Read Up"}
  ```

---

## 10. Batasan & Catatan Arsitektur

- **Degraded Read-Only Mode**: Ketika node Primary mati, sistem berada dalam status *read-only degraded mode*. Operasi baca (*Download* dan *List*) dilayani oleh Backup, sedangkan operasi tulis (*Upload* dan *Delete*) mengembalikan error `UNAVAILABLE`. Node Backup tidak dipromosikan otomatis menjadi Primary baru sesuai spesifikasi desain.
- **MicroCloud Deployment**: Sesuai instruksi desain Tahap 1, deployment MicroCloud dialokasikan sebagai tahap bonus lanjutan (*next deployment*) dan tidak diimplementasikan pada scope dasar Tahap 2–10. Seluruh penamaan host telah menggunakan environment variable sehingga siap dipindahkan ke MicroCloud tanpa mengubah kode sumber.


---

## 11. Arsitektur UAS di Kubernetes

```text
                      gRPC mTLS :50051
  Client CLI  ───────────────────────────►  gateway (Deployment + sidecar audit-tail)
 (port-forward / Ingress passthrough)            │                    │
                                      :50052     │                    │ :50053 (failover baca)
                                                 ▼                    ▼
                                      storage-primary ──────────► storage-backup
                                      (StatefulSet+PVC)  :50053   (StatefulSet+PVC)
                                                      replikasi sinkron
```

Namespace `secure-storage` memakai Pod Security `restricted` dan NetworkPolicy default-deny. Lima kontrol keamanan wajib:

| Kontrol | Implementasi | Berkas |
|---|---|---|
| RBAC least privilege | SA per komponen, token API tidak di-mount, Role/RoleBinding namespaced, tanpa cluster-admin | `k8s/10-serviceaccounts.yaml`, `k8s/11-rbac.yaml` |
| NetworkPolicy | client→gateway, gateway→primary, primary→backup, gateway→backup (failover baca), sisanya ditolak | `k8s/40-networkpolicies.yaml` |
| Secret | `JWT_SECRET` dan sertifikat mTLS dari `Secret`; repo hanya menyimpan template | `k8s/secrets/secret.example.yaml` |
| Hardening | `runAsNonRoot`, `readOnlyRootFilesystem`, `allowPrivilegeEscalation: false`, drop ALL capabilities, `resources` | `k8s/3*.yaml` |
| Audit & observability | audit JSONL dialirkan ke stdout (sidecar), ditambah log pod dan event kluster | `k8s/32-gateway.yaml` |

Detail desain, threat model, dan keputusan: [ARSITEKTUR_KUBERNETES_UAS.md](docs/ARSITEKTUR_KUBERNETES_UAS.md).

---

## 12. Build, Pre-Flight & Deploy ke Kubernetes

### Lingkungan Kluster Aktual Kelompok

| Parameter | Nilai Aktual (`docs/bukti_uas/20261215-113931_all/`) |
|---|---|
| Jalur Cluster | **Minikube v1.37.0 (driver Docker, WSL2) + CNI Calico (single-node lokal)** |
| Node & IP Lab | `minikube` (`control-plane`, `Ready`, `v1.37.0`, Internal-IP `192.168.49.2`, `containerd://2.3.4`) |
| Status Bonus Multisite (Bagian 4.4) | **Tidak diklaim** karena berjalan pada 1 node lokal (`Distinct nodes hosting workloads: 1 (minikube)` pada `05_multisite.log`) |
| Status Pengujian Kluster | **10/10 TC (TC01-TC10) PASS**; drill insiden `INC-01`: `MTTD=+34s`, `MTTR=+41s`, integritas SHA-256 `PASS` |

Prasyarat: Docker, `kubectl`, Minikube v1.37.0 (driver Docker, WSL2) + CNI **Calico** (atau kluster Kubernetes lain yang menegakkan NetworkPolicy seperti Cilium), serta Python 3.11+ (`pip install -r requirements-dev.txt`).

```powershell
# 1. Cek kesiapan Docker, kubectl, CNI NetworkPolicy, image & Secret
.\k8s\scripts\preflight-check.ps1

# 2. Bangun image & muat ke Minikube (opsi lain: -Load kind, -Scan untuk Trivy)
.\k8s\scripts\build-images.ps1 -Load minikube

# 3. Deploy: membuat Secret (JWT acak + sertifikat mTLS SAN kluster), apply manifest, tunggu rollout
.\k8s\scripts\deploy.ps1

# 4. Akses gateway dari klien (mTLS tetap end-to-end)
kubectl port-forward -n secure-storage svc/gateway 50051:50051

# 5. Hapus seluruh deployment (termasuk PVC data)
.\k8s\scripts\teardown.ps1
```

Validasi manifest tanpa mengubah kluster: `kubectl apply --dry-run=client -f k8s/` atau `kubernetes-validate k8s/*.yaml`. Template Secret tersimpan di `k8s/secrets/secret.example.yaml` (tidak ikut `kubectl apply -f k8s/`). Opsional: `kubectl apply -f k8s/optional/ingress.yaml` (ingress-nginx `ssl-passthrough`).

---

## 13. Otomasi Live Demo, Pengujian (TC01–TC10) & Pengemasan Arsip

Matriks uji lengkap (kolom **ID**, **Langkah**, **Ekspektasi Hasil**): [MATRIKS_UJI_TC01_TC10.md](docs/MATRIKS_UJI_TC01_TC10.md).

### A. Pengujian Otomatis Lokal & Audit Statik
Default port uji pada `tests/conftest.py`, `tests/test_system.py`, `client/config.py`, dan `.env.example` telah dipindahkan ke rentang aman **`59070–59072`** (di luar *excluded TCP port range* Windows) sehingga `pytest` langsung lulus tanpa ubah port manual:

```powershell
pip install -r requirements-dev.txt
pytest -v tests/test_k8s_manifests.py tests/test_system.py -k "not tc06"   # 16 uji manifest/SAN/port/DNS + TC01-TC05
.\k8s\scripts\audit-manifests.ps1                                          # audit kredensial, RBAC & hardening
```
*(TC06 dapat dijalankan di kluster via `deploy.ps1` atau via Docker Compose dengan `pytest -v tests/test_system.py -k tc06`. Bukti eksekusi kluster nyata tersimpan di `docs/bukti_uas/20261215-113931_all/`.)*

### B. Live Demo "Anti-Panik" & Perekam Bukti Otomatis (`demo-runner.ps1`)
Skrip `demo-runner.ps1` mendukung menu interaktif maupun flag `-Step` dan otomatis menyimpan seluruh keluaran terminal ber-timestamp ke `docs/bukti_uas/`:

```powershell
# Mode menu interaktif
.\k8s\scripts\demo-runner.ps1

# Mode langsung per segmen (sesuai naskah video D4 berdurasi 9 menit)
.\k8s\scripts\demo-runner.ps1 -Step status     # nodes, >=3 pods, svc, ingress, pvc
.\k8s\scripts\demo-runner.ps1 -Step controls   # 5 kontrol keamanan wajib (RBAC, NP, Secret, hardening, audit)
.\k8s\scripts\demo-runner.ps1 -Step tests      # audit-manifests, TC08 RBAC, TC07 NetworkPolicy, SHA-256 E2E
.\k8s\scripts\demo-runner.ps1 -Step incident   # drill INC-01 (T0-T3), deteksi log/event, pemulihan & SHA-256
.\k8s\scripts\demo-runner.ps1 -Step multisite  # bukti >=2 node, sebaran pod lintas node & validasi scope.txt
.\k8s\scripts\demo-runner.ps1 -Step all        # jalankan seluruh rangkaian berurutan
```

### C. Pengemasan Arsip Final (`package-submission.ps1`)
Skrip ini memeriksa kelengkapan D1–D5 + `scope.txt`, memblokir seluruh file rahasia/sampah (`*.key`, `.venv/`, `__pycache__/`, `.git/`, real Secrets, payload `data/*/files/*`), dan mengemas arsip ke `..\_SUBMISSION_FINAL\UAS_DCSM_<KP>_<Kelompok>.zip`:

```powershell
# Simulasi pemeriksaan kelengkapan & filter keamanan tanpa menulis ZIP
.\scripts\package-submission.ps1 -KP A -Kelompok H-1 -DryRun

# Kemas arsip final (tambahkan -Strict agar gagal jika ada PDF/MP4 yang belum diekspor)
.\scripts\package-submission.ps1 -KP A -Kelompok H-1 -Strict
```

---

## 14. Simulasi Insiden & Runbook

Skenario wajib **INC-01: replikasi primary-backup terhenti**. Pemicu: `kubectl scale statefulset/storage-backup -n secure-storage --replicas=0`. Deteksi dari audit gateway (`"result": "ERROR"`), event, dan log pod; pemulihan dengan `--replicas=1`, lalu verifikasi SHA-256. Pada eksekusi kluster aktual (`docs/bukti_uas/20261215-113931_all/04_incident.log`), baseline `inc_before_20261215114010.txt` diuji dengan hasil `T0=11:40:10+07:00`, `T1=+34s`, `T2=+34s`, `T3=11:40:50+07:00` (`MTTR=+41s`), dan SHA-256 pasca-pemulihan terverifikasi **PASS**. Prosedur lengkap deteksi -> analisis -> penanggulangan -> pemulihan -> pelaporan, serta INC-02 (mismatch SHA-256) dan INC-03 (pod disusupi): [RUNBOOK_INSIDEN.md](docs/RUNBOOK_INSIDEN.md). Skrip drill: `k8s/scripts/incident-drill.ps1` (atau `demo-runner.ps1 -Step incident`). Draf laporan D3: [DRAFT_D3_INCIDENT_RESPONSE.md](deliverables/D3_Incident_Response_Report/DRAFT_D3_INCIDENT_RESPONSE.md).

---

## 15. Generative AI Disclosure

Sesuai ketentuan Spesifikasi Project UAS (Bagian 10), penggunaan Generative AI wajib diungkapkan secara transparan dan dijaga **≤ 30%** dari keseluruhan proyek.

| Bagian Proyek | Dibantu AI | Prompt Utama (Ringkas) | Peran & Validasi Tim |
|---|---|---|---|
| **Arsitektur & Kode Inti UTS** (`gateway/`, `storage/`, `client/`, `proto/`) | Tidak diubah pada tahap UAS (baseline UTS tim tanpa perubahan logika inti) | — | Desain, implementasi gRPC/mTLS/JWT/RBAC/BLP/SHA-256, dan verifikasi penuh oleh tim |
| **Manifest Kubernetes & Perbaikan Runtime** (`k8s/*.yaml`, `scripts/generate_certs.py`, `tests/test_k8s_manifests.py`) | Asisten AI (draf awal & audit statik) | *"Susun manifest K8s dengan 5 kontrol keamanan wajib (RBAC least privilege, NetworkPolicy, Secret template, hardening securityContext, audit JSONL), audit bug defaultMode/write-path/SAN mTLS, dan pindah port uji ke 59070–59072."* | Review setiap manifest, uji `pytest` & `kubernetes-validate`, eksekusi deploy langsung di kluster |
| **Otomasi Demo, Audit & Pengemasan** (`k8s/scripts/*.ps1`, `scripts/package-submission.ps1`) | Asisten AI (kerangka skrip PowerShell) | *"Buat skrip preflight-check, audit-manifests, demo-runner ber-timestamp ke docs/bukti_uas/, dan package-submission.ps1 yang memblokir file rahasia."* | Pengujian langsung di lingkungan lab, perekaman bukti video demo, dan verifikasi isi arsip ZIP |
| **Draf Deliverables & Dokumentasi** (`deliverables/` D1–D5, `MATRIKS_UJI`, `scope.txt`, `README.md`) | Asisten AI (penyusunan struktur draf & generator PPTX) | *"Susun draf siap ekspor D1, D3, naskah video D4 <=10 menit, outline & generator slide D5 10 slide, serta rapikan matriks uji dan scope.txt."* | Pengisian data kluster nyata (T0–T3, IP lab, hasil TC06–TC10), penyuntingan akhir, ekspor PDF/MP4, dan presentasi |
| **Konfirmasi Proporsi Penggunaan AI** | **25% (<= 30%, memenuhi batas maksimal spesifikasi UAS)** | — | Dikonfirmasi oleh Evan Anggie (`160421015`, Kelompok H-1, KP A) |
