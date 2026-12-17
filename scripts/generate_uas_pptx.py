#!/usr/bin/env python3
"""Generate the 10-slide UAS DCSM presentation deck (deliverables/D5_Slides/D5_Slides_UAS.pptx)."""

from pathlib import Path
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt


NAVY = RGBColor(15, 23, 42)        # #0F172A
SLATE_DARK = RGBColor(30, 41, 59)  # #1E293B
SLATE_TEXT = RGBColor(51, 65, 85)  # #334155
MUTED = RGBColor(100, 116, 139)    # #64748B
CYAN = RGBColor(14, 165, 233)      # #0EA5E9
TEAL = RGBColor(13, 148, 136)      # #0D9488
BG_LIGHT = RGBColor(248, 250, 252) # #F8FAFC
CARD_BG = RGBColor(255, 255, 255)
BORDER = RGBColor(203, 213, 225)   # #CBD5E1
WHITE = RGBColor(255, 255, 255)
SOFT_CYAN = RGBColor(224, 242, 254)


def set_bg(slide, color: RGBColor):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_header(slide, title: str, tag: str, page_num: int, total_pages: int = 10):
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(13.333), Inches(1.15))
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY
    bar.line.fill.background()

    accent = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(1.15), Inches(13.333), Inches(0.06))
    accent.fill.solid()
    accent.fill.fore_color.rgb = CYAN
    accent.line.fill.background()

    tb_tag = slide.shapes.add_textbox(Inches(0.6), Inches(0.14), Inches(9.5), Inches(0.28))
    p_tag = tb_tag.text_frame.paragraphs[0]
    p_tag.text = tag.upper()
    p_tag.font.name = "Segoe UI"
    p_tag.font.size = Pt(10)
    p_tag.font.bold = True
    p_tag.font.color.rgb = CYAN

    tb_title = slide.shapes.add_textbox(Inches(0.6), Inches(0.38), Inches(11.3), Inches(0.65))
    p_title = tb_title.text_frame.paragraphs[0]
    p_title.text = title
    p_title.font.name = "Segoe UI"
    p_title.font.size = Pt(24)
    p_title.font.bold = True
    p_title.font.color.rgb = WHITE

    # Footer
    footer_line = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), Inches(7.05), Inches(12.133), Inches(0.015))
    footer_line.fill.solid()
    footer_line.fill.fore_color.rgb = BORDER
    footer_line.line.fill.background()

    tb_foot = slide.shapes.add_textbox(Inches(0.6), Inches(7.10), Inches(9.5), Inches(0.3))
    pf = tb_foot.text_frame.paragraphs[0]
    pf.text = "UAS Distributed Computing Security Model | KP A - Kelompok H-1 | Namespace: secure-storage"
    pf.font.name = "Segoe UI"
    pf.font.size = Pt(9.5)
    pf.font.color.rgb = MUTED

    tb_pg = slide.shapes.add_textbox(Inches(11.5), Inches(7.10), Inches(1.233), Inches(0.3))
    pp = tb_pg.text_frame.paragraphs[0]
    pp.alignment = PP_ALIGN.RIGHT
    pp.text = f"{page_num} / {total_pages}"
    pp.font.name = "Segoe UI"
    pp.font.size = Pt(10)
    pp.font.bold = True
    pp.font.color.rgb = SLATE_DARK


def add_card(slide, left, top, width, height, heading: str, bullets: list[str], accent_color: RGBColor = CYAN):
    card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(left), Inches(top), Inches(width), Inches(height))
    card.adjustments[0] = 0.03
    card.fill.solid()
    card.fill.fore_color.rgb = CARD_BG
    card.line.color.rgb = BORDER
    card.line.width = Pt(1)

    stripe = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(left), Inches(top), Inches(0.09), Inches(height))
    stripe.fill.solid()
    stripe.fill.fore_color.rgb = accent_color
    stripe.line.fill.background()

    tb = slide.shapes.add_textbox(Inches(left + 0.25), Inches(top + 0.16), Inches(width - 0.38), Inches(height - 0.26))
    tf = tb.text_frame
    tf.word_wrap = True

    p0 = tf.paragraphs[0]
    p0.text = heading
    p0.font.name = "Segoe UI"
    p0.font.size = Pt(15)
    p0.font.bold = True
    p0.font.color.rgb = NAVY
    p0.space_after = Pt(8)

    for b in bullets:
        p = tf.add_paragraph()
        p.text = f"• {b}"
        p.font.name = "Segoe UI"
        p.font.size = Pt(12.5)
        p.font.color.rgb = SLATE_TEXT
        p.space_after = Pt(6)


def set_notes(slide, text: str):
    notes = slide.notes_slide.notes_text_frame
    notes.text = text


def add_styled_table(slide, left, top, width, height, headers: list[str], rows: list[list[str]], col_widths: list[float]):
    shape = slide.shapes.add_table(len(rows) + 1, len(headers), Inches(left), Inches(top), Inches(width), Inches(height))
    table = shape.table
    for idx, w in enumerate(col_widths):
        table.columns[idx].width = Inches(w)

    for c, h in enumerate(headers):
        cell = table.cell(0, c)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = cell.text_frame.paragraphs[0]
        p.text = h
        p.font.name = "Segoe UI"
        p.font.size = Pt(11.5)
        p.font.bold = True
        p.font.color.rgb = WHITE

    for r_idx, row in enumerate(rows, start=1):
        bg = CARD_BG if r_idx % 2 == 1 else BG_LIGHT
        for c_idx, val in enumerate(row):
            cell = table.cell(r_idx, c_idx)
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            p = cell.text_frame.paragraphs[0]
            p.text = val
            p.font.name = "Segoe UI"
            p.font.size = Pt(10.5)
            p.font.bold = (c_idx == 0)
            p.font.color.rgb = NAVY if c_idx == 0 else SLATE_TEXT


def build_presentation(output_path: Path):
    prs = Presentation()
    prs.slide_width = Inches(13.333)
    prs.slide_height = Inches(7.5)
    blank = prs.slide_layouts[6]

    # Slide 1: Cover
    s1 = prs.slides.add_slide(blank)
    set_bg(s1, NAVY)
    band = s1.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), Inches(0.32), Inches(7.5))
    band.fill.solid()
    band.fill.fore_color.rgb = CYAN
    band.line.fill.background()

    tb_kicker = s1.shapes.add_textbox(Inches(0.9), Inches(1.1), Inches(10), Inches(0.4))
    pk = tb_kicker.text_frame.paragraphs[0]
    pk.text = "PROYEK UAS | DISTRIBUTED COMPUTING SECURITY MODEL (DCSM)"
    pk.font.name = "Segoe UI"
    pk.font.size = Pt(13)
    pk.font.bold = True
    pk.font.color.rgb = CYAN

    tb_main = s1.shapes.add_textbox(Inches(0.9), Inches(1.65), Inches(11.5), Inches(1.7))
    tf_main = tb_main.text_frame
    tf_main.word_wrap = True
    pm = tf_main.paragraphs[0]
    pm.text = "Secure Distributed File Storage\ndi Kubernetes"
    pm.font.name = "Segoe UI"
    pm.font.size = Pt(42)
    pm.font.bold = True
    pm.font.color.rgb = WHITE

    tb_sub = s1.shapes.add_textbox(Inches(0.9), Inches(3.55), Inches(11.2), Inches(0.9))
    tf_sub = tb_sub.text_frame
    tf_sub.word_wrap = True
    ps = tf_sub.paragraphs[0]
    ps.text = "Migrasi Sistem Penyimpanan Terdistribusi (gRPC, mTLS, JWT, RBAC, Bell-LaPadula, SHA-256) dengan 5 Kontrol Keamanan Cloud, Pengujian TC01-TC10, dan Simulasi Insiden INC-01."
    ps.font.name = "Segoe UI"
    ps.font.size = Pt(16)
    ps.font.color.rgb = RGBColor(203, 213, 225)

    meta_box = s1.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(0.9), Inches(4.95), Inches(11.5), Inches(1.6))
    meta_box.adjustments[0] = 0.05
    meta_box.fill.solid()
    meta_box.fill.fore_color.rgb = SLATE_DARK
    meta_box.line.color.rgb = CYAN
    tb_m = s1.shapes.add_textbox(Inches(1.2), Inches(5.18), Inches(10.9), Inches(1.2))
    tfm = tb_m.text_frame
    tfm.word_wrap = True
    for idx, line in enumerate([
        "Kelompok H-1  |  KP: A  |  Namespace Kubernetes: secure-storage",
        "Penyusun / Anggota: Evan Anggie (160421015, Kelompok H-1)",
        "Deliverables: D1 (Desain & Keamanan) · D2 (Repo & K8s YAML) · D3 (Laporan Insiden) · D4 (Video <=10m) · D5 (Slide)",
    ]):
        p = tfm.paragraphs[0] if idx == 0 else tfm.add_paragraph()
        p.text = line
        p.font.name = "Segoe UI"
        p.font.size = Pt(13)
        p.font.bold = (idx == 0)
        p.font.color.rgb = WHITE if idx < 2 else RGBColor(148, 163, 184)
        p.space_after = Pt(6)
    set_notes(s1, "Perkenalkan Kelompok H-1 dan jelaskan fokus proyek UAS: memigrasikan sistem Secure Distributed File Storage dari UTS ke Kubernetes dengan lima kontrol keamanan cloud dan simulasi insiden terukur.")

    # Slide 2: UTS -> UAS Transition
    s2 = prs.slides.add_slide(blank)
    set_bg(s2, BG_LIGHT)
    add_header(s2, "Dari Baseline UTS ke Arsitektur Cloud-Native UAS", "01 | Ruang Lingkup Migrasi", 2)
    add_card(s2, 0.6, 1.5, 5.9, 5.2, "Baseline UTS (Dipertahankan Tanpa Ubah Logika Inti)", [
        "API Gateway sebagai Security Enforcement Point tunggal (port 50051).",
        "Mutual TLS (X.509) dengan require_client_auth=True dan autentikasi JWT HS256 fail-closed.",
        "Kontrol akses berlapis: RBAC (user/admin) dan Bell-LaPadula (No Read Up, No Write Down).",
        "Replikasi sinkron Primary -> Backup dengan staging atomik dan rollback saat gagal ACK.",
        "Verifikasi integritas SHA-256 fail-closed (DATA_LOSS tanpa failover saat tampering).",
    ], NAVY)
    add_card(s2, 6.8, 1.5, 5.93, 5.2, "Peningkatan Infrastruktur UAS di Kubernetes", [
        "Orkestrasi 3 workload: Deployment gateway (+ sidecar audit-tail) & 2 StatefulSet + PVC 1 GiB.",
        "5 kontrol cloud wajib: RBAC least privilege, NetworkPolicy default-deny, Secret non-repo, hardening PSA restricted, dan observability terstruktur.",
        "Kompatibilitas permission runtime non-root: volume Secret gateway-mtls disetel ke mode 0444 agar UID 10001 dapat membaca sertifikat mTLS.",
        "Sertifikat X.509 dengan SAN DNS internal kluster untuk gateway, storage-primary, dan storage-backup.",
        "Port uji otomatis dipindah ke 59070-59072 (bebas bentrok excluded port Windows).",
    ], CYAN)
    set_notes(s2, "Jelaskan bahwa logika inti UTS tetap utuh sementara lapisan deployment dan keamanan infrastruktur diperkuat di Kubernetes, termasuk kompatibilitas permission volume Secret untuk container non-root.")

    # Slide 3: Kubernetes Architecture
    s3 = prs.slides.add_slide(blank)
    set_bg(s3, BG_LIGHT)
    add_header(s3, "Arsitektur Komponen di Namespace secure-storage", "02 | Arsitektur Target", 3)

    boxes = [
        (0.6, 1.8, 2.3, 2.1, "Client CLI", "mTLS X.509 + JWT\nvia port-forward /\nIngress passthrough", SLATE_DARK),
        (3.5, 1.8, 2.9, 2.1, "Deployment: gateway", "Container: gateway (:50051)\nSidecar: audit-tail\nSA: gateway | UID 10001", NAVY),
        (7.1, 1.55, 2.7, 1.9, "StatefulSet:\nstorage-primary", "Port :50052 (R/W)\nPVC 1Gi (/app/data/primary)\nSA: storage-primary", TEAL),
        (10.2, 1.55, 2.53, 1.9, "StatefulSet:\nstorage-backup", "Port :50053 (Replica)\nPVC 1Gi (/app/data/backup)\nSA: storage-backup", CYAN),
    ]
    for l, t, w, h, title_b, body_b, col in boxes:
        shp = s3.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(l), Inches(t), Inches(w), Inches(h))
        shp.adjustments[0] = 0.05
        shp.fill.solid()
        shp.fill.fore_color.rgb = col
        shp.line.fill.background()
        tb = s3.shapes.add_textbox(Inches(l + 0.14), Inches(t + 0.16), Inches(w - 0.28), Inches(h - 0.28))
        tf = tb.text_frame
        tf.word_wrap = True
        p0 = tf.paragraphs[0]
        p0.text = title_b
        p0.font.name = "Segoe UI"
        p0.font.size = Pt(13.5)
        p0.font.bold = True
        p0.font.color.rgb = WHITE
        p0.space_after = Pt(6)
        for line in body_b.splitlines():
            p = tf.add_paragraph()
            p.text = line
            p.font.name = "Segoe UI"
            p.font.size = Pt(10.5)
            p.font.color.rgb = RGBColor(226, 232, 240)

    add_styled_table(
        s3, 0.6, 4.25, 12.13, 2.45,
        ["Alur Komunikasi", "Sumber -> Tujuan", "Port & Protokol", "Fungsi & Kontrol"],
        [
            ["Akses Klien", "Client CLI -> gateway", "50051/tcp (gRPC mTLS)", "Autentikasi X.509 + JWT, RBAC, Bell-LaPadula"],
            ["Operasi Utama", "gateway -> storage-primary", "50052/tcp (gRPC)", "Upload, Download, List, Delete + SHA-256"],
            ["Replikasi Sinkron", "storage-primary -> storage-backup", "50053/tcp (gRPC)", "Replikasi wajib ACK; rollback jika gagal"],
            ["Failover Baca", "gateway -> storage-backup", "50053/tcp (gRPC)", "Aktif hanya jika Primary UNAVAILABLE (TC05)"],
        ],
        [2.2, 3.3, 2.4, 4.23],
    )
    set_notes(s3, "Uraikan 3 komponen utama di namespace secure-storage, penggunaan StatefulSet + PVC untuk persistensi data, dan empat jalur lalu lintas yang diizinkan secara eksplisit.")

    # Slide 4: Controls 1 & 2 (RBAC & NetworkPolicy)
    s4 = prs.slides.add_slide(blank)
    set_bg(s4, BG_LIGHT)
    add_header(s4, "Kontrol 1 & 2: RBAC Least Privilege & NetworkPolicy", "03 | Isolasi Identitas & Jaringan", 4)
    add_card(s4, 0.6, 1.5, 5.9, 5.2, "Kontrol 1: RBAC Least Privilege", [
        "Manifest: k8s/10-serviceaccounts.yaml & k8s/11-rbac.yaml.",
        "ServiceAccount terpisah per komponen (gateway, storage-primary, storage-backup, auditor); tidak memakai SA default.",
        "automountServiceAccountToken: false pada semua pod sehingga token API kluster tidak dipasang di dalam container.",
        "Role/RoleBinding bersifat namespaced: komponen hanya boleh get ConfigMap miliknya; auditor hanya read-only (pods, pods/log, events).",
        "Nol ClusterRole, nol ClusterRoleBinding, nol cluster-admin, nol wildcard '*', nol izin membaca secrets (teruji di TC08).",
    ], NAVY)
    add_card(s4, 6.8, 1.5, 5.93, 5.2, "Kontrol 2: NetworkPolicy Zero-Trust", [
        "Manifest: k8s/40-networkpolicies.yaml.",
        "Kebijakan default-deny-all memblokir seluruh trafik Ingress dan Egress di namespace secure-storage.",
        "Allow-list ketat berbasis label pod dan port: client->gateway:50051, gateway->primary:50052, primary->backup:50053, gateway->backup:50053, serta DNS kube-dns:53.",
        "Pod asing dari namespace lain dan akses langsung klien ke storage-primary:50052 diblokir (teruji di TC07).",
        "preflight-check.ps1 otomatis memperingatkan bila CNI kluster (kindnet/flannel) tidak menegakkan NetworkPolicy.",
    ], TEAL)
    set_notes(s4, "Jelaskan prinsip least privilege pada RBAC (tanpa cluster-admin) dan zero-trust NetworkPolicy yang mencegah gerak lateral ke node storage.")

    # Slide 5: Controls 3 & 4 (Secrets, SAN, Hardening)
    s5 = prs.slides.add_slide(blank)
    set_bg(s5, BG_LIGHT)
    add_header(s5, "Kontrol 3 & 4: Secret, mTLS Cluster SAN & Hardening", "04 | Kredensial & Runtime Security", 5)
    add_card(s5, 0.6, 1.5, 5.9, 5.2, "Kontrol 3: Manajemen Secret & X.509 SAN", [
        "JWT_SECRET disuntik lewat secretKeyRef dari Secret gateway-jwt; material mTLS dari volume Secret gateway-mtls.",
        "Repositori bebas kredensial asli: hanya menyimpan template placeholder k8s/secrets/secret.example.yaml (REPLACE_ME*).",
        "create-secrets.ps1 membuat Secret langsung di kluster dari bahan lokal tanpa menyentuh Git.",
        "scripts/generate_certs.py menerbitkan sertifikat server untuk gateway, storage-primary, dan storage-backup lengkap dengan SAN DNS kluster (*.secure-storage.svc.cluster.local & *.uas-dcsm.svc.cluster.local).",
        "audit-manifests.ps1 memindai k8s/, Dockerfile, dan Git untuk membuktikan nol *.key dan nol rahasia plaintext.",
    ], CYAN)
    add_card(s5, 6.8, 1.5, 5.93, 5.2, "Kontrol 4: securityContext & PSA Restricted", [
        "Namespace secure-storage menegakkan Pod Security Admission profile: restricted.",
        "Pod: runAsNonRoot: true, runAsUser/runAsGroup/fsGroup: 10001, seccompProfile: RuntimeDefault.",
        "Container (termasuk sidecar audit-tail): allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities.drop: [ALL], dan batas resources CPU/memory.",
        "Seluruh path tulis runtime (/app/logs, /app/data/*, /tmp) terpasang ke emptyDir/PVC; ConfigMap menyetel PYTHONDONTWRITEBYTECODE=1, HOME=/tmp, TMPDIR=/tmp.",
        "Volume Secret gateway-mtls memakai defaultMode: 0444 agar UID 10001 dapat membaca sertifikat secara read-only.",
    ], NAVY)
    set_notes(s5, "Sorot cara penyimpanan Secret tanpa bocor ke Git, kelengkapan SAN DNS internal kluster pada sertifikat X.509, dan audit path tulis runtime terhadap readOnlyRootFilesystem.")

    # Slide 6: Control 5 & SHA-256 Integrity
    s6 = prs.slides.add_slide(blank)
    set_bg(s6, BG_LIGHT)
    add_header(s6, "Kontrol 5: Observability Audit JSONL & Integritas SHA-256", "05 | Auditabilitas & Integritas", 6)
    add_card(s6, 0.6, 1.5, 5.9, 5.2, "Sinyal Observability Berlapis", [
        "Audit Log Terstruktur (gateway/audit.py): JSON Lines ke /app/logs/audit.jsonl dengan field timestamp, username, action, resource, classification, result (ALLOW/DENY/ERROR), dan reason.",
        "Sidecar audit-tail (busybox:1.36.1): mengalirkan audit.jsonl ke stdout sehingga dapat dipantau lewat kubectl logs -c audit-tail.",
        "Log aplikasi pod (gateway, storage-primary, storage-backup) dan event kluster (kubectl get events) melengkapi korelasi insiden.",
        "demo-runner.ps1 merekam seluruh keluaran bukti secara otomatis ke docs/bukti_uas/<timestamp>/.",
    ], TEAL)
    add_card(s6, 6.8, 1.5, 5.93, 5.2, "Jaminan Integritas Data SHA-256", [
        "Upload: validasi anti path-traversal -> hitung SHA-256 -> tulis ke .staging/ -> replikasi sinkron ke Backup -> commit atomik ke files/ & metadata.json.",
        "Rollback Atomik: bila Backup gagal ACK, file di .staging/ dihapus tanpa menyentuh katalog.",
        "Download (TC03): SHA-256 file fisik dihitung ulang dan dicocokkan terhadap metadata.json; ketidakcocokan mengembalikan DATA_LOSS.",
        "Pemisahan tegas: DATA_LOSS memblokir failover (mencegah penyamaran tampering), sedangkan UNAVAILABLE memicu failover baca ke Backup (TC05).",
    ], CYAN)
    set_notes(s6, "Tekankan perbedaan respons sistem antara serangan integritas (TC03 -> DATA_LOSS fail-closed) dan kegagalan node (TC05 -> read failover ke Backup).")

    # Slide 7: Test Matrix TC01-TC10
    s7 = prs.slides.add_slide(blank)
    set_bg(s7, BG_LIGHT)
    add_header(s7, "Matriks Pengujian TC01-TC10 & Otomasi Live Demo", "06 | Verifikasi & Validasi", 7)
    add_styled_table(
        s7, 0.6, 1.45, 12.13, 4.65,
        ["ID", "Skenario Uji", "Mekanisme / Skrip", "Ekspektasi Hasil"],
        [
            ["TC01", "Upload valid & replikasi sinkron", "pytest (port 59070-59072) / demo-runner", "File & SHA-256 identik di Primary & Backup; audit ALLOW"],
            ["TC02", "Bell-LaPadula No Read Up", "pytest / client CLI (alice -> SECRET)", "PERMISSION_DENIED; audit DENY; file tidak terkirim"],
            ["TC03", "Deteksi tampering SHA-256", "pytest / ubah byte disk -> download", "DATA_LOSS; failover diblokir; audit ERROR"],
            ["TC04", "Penolakan mTLS (plaintext / rogue CA)", "pytest / client --no-mtls", "Handshake TLS gagal sebelum RPC aplikasi"],
            ["TC05", "Primary mati -> failover baca Backup", "pytest / scale primary=0", "Download & List sukses via Backup; Upload/Delete UNAVAILABLE"],
            ["TC06", "Kesiapan deployment < 180 detik", "deploy.ps1 / demo-runner -Step status", "PASS: 3 komponen Running & Ready + 2 PVC Bound (Minikube v1.37.0)"],
            ["TC07", "NetworkPolicy allow/deny (Calico)", "k8s/scripts/test-tc07-networkpolicy.ps1", "PASS (6/6 probe): rogue & direct-storage BLOCKED; client->gateway ALLOWED"],
            ["TC08", "RBAC least privilege & impersonation", "k8s/scripts/test-tc08-rbac.ps1", "PASS: get secrets/create pods ditolak; 0 ClusterRoleBinding"],
            ["TC09", "Audit statik manifest & hardening", "pytest test_k8s_manifests.py + audit-manifests.ps1", "PASS: 16/16 test + audit lulus; PSA restricted & UID 10001 aktif"],
            ["TC10", "Drill insiden INC-01 & pemulihan", "k8s/scripts/incident-drill.ps1", "PASS: MTTD=+34s, MTTR=+41s; audit ERROR->ALLOW; SHA-256 PASS"],
        ],
        [0.9, 3.2, 3.7, 4.33],
    )
    tb_note = s7.shapes.add_textbox(Inches(0.6), Inches(6.28), Inches(12.13), Inches(0.55))
    pn = tb_note.text_frame.paragraphs[0]
    pn.text = "Hasil kluster aktual (Minikube v1.37.0 + Calico): 10/10 TC (TC01-TC10) PASS & 21/21 automated tests LULUS. Bukti: docs/bukti_uas/20261215-113931_all/."
    pn.font.name = "Segoe UI"
    pn.font.size = Pt(11.5)
    pn.font.bold = True
    pn.font.color.rgb = TEAL
    set_notes(s7, "Ringkas 10 skenario uji (melebihi syarat minimal 8 skenario). Tunjukkan bahwa uji otomatis sudah lulus tanpa ubah port manual, dan skrip demo-runner.ps1 menjalankan uji kluster secara terpadu.")

    # Slide 8: Incident Simulation INC-01
    s8 = prs.slides.add_slide(blank)
    set_bg(s8, BG_LIGHT)
    add_header(s8, "Simulasi Insiden INC-01: Timeline, Deteksi & Pemulihan", "07 | Incident Response", 8)

    phases = [
        ("T0: Pemicu (11:40:10)", "kubectl scale\nstorage-backup\n--replicas=0\nUpload ditolak,\nPrimary rollback", RGBColor(220, 38, 38)),
        ("T1: Deteksi (+34s)", "11:40:44 WIB\nAudit JSONL:\nresult = ERROR\n+ kubectl get events\nKilling storage-backup-0", RGBColor(217, 119, 6)),
        ("T2: Remediasi (+34s)", "11:40:44 WIB\nIsolasi read-only\nScale storage-backup\nkembali ke 1\nPVC terpasang lagi", CYAN),
        ("T3: Verifikasi (+41s)", "11:40:50 WIB\nRollout Ready 1/1\nUpload baru ALLOW\nDownload baseline\nSHA-256 cocok (PASS)", TEAL),
    ]
    for i, (ptitle, pbody, pcol) in enumerate(phases):
        x = 0.6 + i * 3.1
        box = s8.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(1.55), Inches(2.85), Inches(2.65))
        box.adjustments[0] = 0.05
        box.fill.solid()
        box.fill.fore_color.rgb = CARD_BG
        box.line.color.rgb = pcol
        box.line.width = Pt(2)

        hdr = s8.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(1.55), Inches(2.85), Inches(0.5))
        hdr.fill.solid()
        hdr.fill.fore_color.rgb = pcol
        hdr.line.fill.background()
        th = s8.shapes.add_textbox(Inches(x + 0.12), Inches(1.62), Inches(2.6), Inches(0.36))
        pth = th.text_frame.paragraphs[0]
        pth.text = ptitle
        pth.font.name = "Segoe UI"
        pth.font.size = Pt(13)
        pth.font.bold = True
        pth.font.color.rgb = WHITE

        tb = s8.shapes.add_textbox(Inches(x + 0.15), Inches(2.15), Inches(2.55), Inches(1.95))
        tf = tb.text_frame
        tf.word_wrap = True
        for li, ln in enumerate(pbody.splitlines()):
            p = tf.paragraphs[0] if li == 0 else tf.add_paragraph()
            p.text = ln
            p.font.name = "Segoe UI"
            p.font.size = Pt(11.5)
            p.font.color.rgb = SLATE_TEXT
            p.space_after = Pt(3)

    add_card(s8, 0.6, 4.5, 12.13, 2.25, "Ringkasan Dampak & Tindak Lanjut (Laporan D3 & docs/RUNBOOK_INSIDEN.md)", [
        "Dampak CIA: Confidentiality & Integrity terjaga penuh (rollback staging mencegah data parsial); Availability masuk degraded read-only selama 41 dtk hingga T3.",
        "Metrik aktual drill kluster (Minikube v1.37.0 + Calico, 2026-12-15): MTTD (T1 - T0) = +34 dtk | MTTR (T3 - T0) = +41 dtk | Baseline inc_before_20261215114010.txt SHA-256 PASS.",
        "Pencegahan: alerting otomatis pada result=ERROR, PodDisruptionBudget, replika lintas node, dan log collector eksternal.",
    ], NAVY)
    set_notes(s8, "Jelaskan alur INC-01 sesuai runbook dengan metrik nyata kluster (MTTD +34s, MTTR +41s, bukti 04_incident.log), dan tegaskan bahwa data baseline tidak hilang berkat PVC serta hash SHA-256 tervalidasi.")

    # Slide 9: Multisite & Lab Scope
    s9 = prs.slides.add_slide(blank)
    set_bg(s9, BG_LIGHT)
    add_header(s9, "Topologi Kluster Aktual, Status Multisite & Batasan scope.txt", "08 | Topologi Lab & Pengemasan", 9)
    add_card(s9, 0.6, 1.5, 5.9, 5.2, "Kluster Aktual & Status Multisite (Bagian 4.4)", [
        "Kluster aktual: Minikube v1.37.0 (driver Docker, WSL2) + CNI Calico pada 1 node lokal (minikube, IP privat 192.168.49.2).",
        "Status bonus multisite (Bagian 4.4): TIDAK diklaim karena seluruh workload berjalan pada 1 node (Distinct nodes hosting workloads: 1 (minikube)).",
        "Manifest tetap memasang topologySpreadConstraints (maxSkew: 1, kubernetes.io/hostname) agar siap untuk kluster >= 2 node.",
        "Kepatuhan scope.txt: seluruh uji berjalan di jaringan lab privat; 0 port kluster/aplikasi (6443/8443, 10250, 50051) terbuka ke jaringan kampus/publik.",
        "Seluruh Service bertipe ClusterIP; akses klien hanya melalui kubectl port-forward 127.0.0.1:50051 dengan mTLS end-to-end.",
    ], TEAL)
    add_card(s9, 6.8, 1.5, 5.93, 5.2, "Otomasi Pengemasan Arsip Final", [
        "Skrip scripts/package-submission.ps1 -KP A -Kelompok H-1 membentuk arsip ..\\_SUBMISSION_FINAL\\UAS_DCSM_A_H-1.zip.",
        "Memeriksa kelengkapan seluruh deliverable wajib: D1 PDF, D2 source + k8s YAML + README, D3 PDF, D4 MP4, D5 PPTX/PDF, dan scope.txt.",
        "Memblokir keras seluruh file rahasia & sampah: *.key, *.pem, .venv/, __pycache__/, .git/, k8s/secrets/* selain secret.example.yaml, serta data/*/files/*.",
        "Menampilkan tabel status READY vs MISSING sebelum pengumpulan akhir.",
    ], CYAN)
    set_notes(s9, "Sampaikan kepatuhan batas jaringan pada scope.txt dan keamanan pengemasan arsip final agar tidak ada private key atau file runtime yang ikut terkirim.")

    # Slide 10: AI Disclosure & Conclusion
    s10 = prs.slides.add_slide(blank)
    set_bg(s10, BG_LIGHT)
    add_header(s10, "Generative AI Disclosure (<= 30%) & Kesimpulan", "09 | Transparansi & Penutup", 10)
    add_styled_table(
        s10, 0.6, 1.48, 12.13, 2.85,
        ["Area Pekerjaan", "Peran Asisten AI (Terbatas)", "Peran & Validasi Tim"],
        [
            ["Arsitektur & Kode Inti UTS", "Tanpa perubahan logika penyimpanan inti UTS", "Perancangan & implementasi penuh oleh tim"],
            ["Manifest K8s & Audit Statik", "Draf YAML, pemeriksaan bug defaultMode & SAN", "Review manifest, deploy, & uji langsung di kluster"],
            ["Skrip Demo, Uji & Pengemasan", "Otomasi PowerShell (preflight, demo-runner, packaging)", "Eksekusi demo, perekaman bukti & verifikasi hasil"],
            ["Dokumentasi & Slide (D1-D5)", "Penyusunan kerangka draf & generator PPTX", "Pengisian data kluster nyata, suntingan akhir & presentasi"],
        ],
        [3.1, 4.5, 4.53],
    )

    add_card(s10, 0.6, 4.55, 12.13, 2.25, "Konfirmasi Proporsi & Kesimpulan Akhir", [
        "Proporsi penggunaan Generative AI terhadap keseluruhan proyek: 25% (<= 30%, memenuhi batas maksimal spesifikasi UAS; rinci pada README Bagian 15).",
        "Sistem UTS berhasil di-deploy ke Minikube v1.37.0 + CNI Calico dengan 3 komponen ter-hardening (PSA restricted), 5 kontrol keamanan cloud, dan verifikasi SHA-256.",
        "Seluruh 10/10 skenario uji (TC01-TC10) PASS, simulasi insiden INC-01 tuntas dengan MTTR=+41s, dan bukti kluster tersimpan di docs/bukti_uas/20261215-113931_all/.",
    ], NAVY)
    set_notes(s10, "Tegaskan transparansi Generative AI Disclosure dengan proporsi di bawah 30%, rangkum capaian utama UAS, dan tutup presentasi untuk masuk ke live demo / tanya jawab.")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))
    print(f"Generated {len(prs.slides)}-slide presentation: {output_path.resolve()}")


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent
    out = project_root / "deliverables" / "D5_Slides" / "D5_Slides_UAS.pptx"
    build_presentation(out)
