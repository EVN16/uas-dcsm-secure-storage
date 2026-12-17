import os
import time
import json
import shutil
import tempfile
import subprocess
import uuid
import pytest
import grpc
from concurrent import futures
from pathlib import Path

from proto import storage_pb2, storage_pb2_grpc
from storage.server import StorageServiceServicer
from gateway.server import GatewayServiceServicer
from gateway.auth import create_token

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CERTS_DIR = PROJECT_ROOT / "certs"


@pytest.fixture
def system_env():
    """Setup an isolated in-process cluster with mTLS Gateway, Primary Storage, and Backup Storage."""
    prim_dir = Path(tempfile.mkdtemp(prefix="sys_prim_"))
    bak_dir = Path(tempfile.mkdtemp(prefix="sys_bak_"))
    audit_file = prim_dir / "audit.jsonl"

    prim_port = int(os.getenv("TEST_PRIMARY_PORT", "59070"))
    bak_port = int(os.getenv("TEST_BACKUP_PORT", "59071"))
    gw_port = int(os.getenv("TEST_GATEWAY_PORT", "59072"))

    # 1. Backup Storage Server
    bak_server = grpc.server(futures.ThreadPoolExecutor(max_workers=5))
    bak_servicer = StorageServiceServicer(
        node_role="backup",
        data_dir=str(bak_dir),
    )
    storage_pb2_grpc.add_SecureFileServiceServicer_to_server(bak_servicer, bak_server)
    bak_server.add_insecure_port(f"127.0.0.1:{bak_port}")
    bak_server.start()

    # 2. Primary Storage Server
    prim_server = grpc.server(futures.ThreadPoolExecutor(max_workers=5))
    prim_servicer = StorageServiceServicer(
        node_role="primary",
        data_dir=str(prim_dir),
        backup_address=f"127.0.0.1:{bak_port}",
    )
    storage_pb2_grpc.add_SecureFileServiceServicer_to_server(prim_servicer, prim_server)
    prim_server.add_insecure_port(f"127.0.0.1:{prim_port}")
    prim_server.start()

    # 3. Gateway Server with mTLS enabled
    gw_server = grpc.server(futures.ThreadPoolExecutor(max_workers=5))
    gw_servicer = GatewayServiceServicer(
        primary_address=f"127.0.0.1:{prim_port}",
        backup_address=f"127.0.0.1:{bak_port}",
        audit_log_path=str(audit_file),
    )
    storage_pb2_grpc.add_SecureFileServiceServicer_to_server(gw_servicer, gw_server)

    ca_cert = (CERTS_DIR / "ca.crt").read_bytes()
    gw_cert = (CERTS_DIR / "gateway.crt").read_bytes()
    gw_key = (CERTS_DIR / "gateway.key").read_bytes()

    server_creds = grpc.ssl_server_credentials(
        private_key_certificate_chain_pairs=[(gw_key, gw_cert)],
        root_certificates=ca_cert,
        require_client_auth=True,
    )
    gw_server.add_secure_port(f"127.0.0.1:{gw_port}", server_creds)
    gw_server.start()

    # Client credentials
    client_creds = grpc.ssl_channel_credentials(
        root_certificates=ca_cert,
        private_key=(CERTS_DIR / "client.key").read_bytes(),
        certificate_chain=(CERTS_DIR / "client.crt").read_bytes(),
    )

    channel = grpc.secure_channel(f"localhost:{gw_port}", client_creds)
    stub = storage_pb2_grpc.SecureFileServiceStub(channel)

    yield {
        "stub": stub,
        "channel": channel,
        "gw_port": gw_port,
        "prim_port": prim_port,
        "bak_port": bak_port,
        "prim_server": prim_server,
        "bak_server": bak_server,
        "gw_server": gw_server,
        "prim_dir": prim_dir,
        "bak_dir": bak_dir,
        "audit_file": audit_file,
    }

    channel.close()
    gw_server.stop(grace=0)
    prim_server.stop(grace=0)
    bak_server.stop(grace=0)
    shutil.rmtree(prim_dir, ignore_errors=True)
    shutil.rmtree(bak_dir, ignore_errors=True)


# ============================================================================
# TC-01: VALID UPLOAD + SYNCHRONOUS REPLICATION
# ============================================================================
def test_tc01_upload_and_replication(system_env):
    """TC-01: Valid user uploads file; verified in Primary and Backup; audit ALLOW."""
    stub = system_env["stub"]
    prim_dir = system_env["prim_dir"]
    bak_dir = system_env["bak_dir"]
    audit_file = system_env["audit_file"]

    content = b"TC-01 Confidential Asset Data"
    token = create_token("evan")
    auth_meta = [("authorization", f"Bearer {token}")]

    # Upload via Gateway
    up_res = stub.Upload(
        storage_pb2.UploadRequest(
            filename="asset.pdf",
            content=content,
            owner="evan",
            classification="CONFIDENTIAL",
        ),
        metadata=auth_meta,
    )

    assert up_res.success is True
    assert up_res.metadata.filename == "asset.pdf"
    assert up_res.metadata.owner == "evan"
    assert up_res.metadata.classification == "CONFIDENTIAL"

    # Verify physical existence and identical content on Primary and Backup
    prim_file = prim_dir / "files" / "asset.pdf"
    bak_file = bak_dir / "files" / "asset.pdf"

    assert prim_file.exists(), "File must exist on Primary storage"
    assert bak_file.exists(), "Replica must exist on Backup storage"
    assert prim_file.read_bytes() == content
    assert bak_file.read_bytes() == content

    # Verify metadata consistency
    prim_meta = json.loads((prim_dir / "metadata.json").read_text(encoding="utf-8"))["asset.pdf"]
    bak_meta = json.loads((bak_dir / "metadata.json").read_text(encoding="utf-8"))["asset.pdf"]

    assert prim_meta["sha256"] == bak_meta["sha256"]
    assert prim_meta["file_id"] == bak_meta["file_id"]

    # Verify audit ALLOW
    audit_lines = audit_file.read_text(encoding="utf-8").strip().splitlines()
    records = [json.loads(l) for l in audit_lines]
    allow_events = [r for r in records if r["result"] == "ALLOW" and r["action"] == "UPLOAD" and r["resource"] == "asset.pdf"]
    assert len(allow_events) >= 1


# ============================================================================
# TC-02: BELL-LaPADULA NO READ UP VIOLATION
# ============================================================================
def test_tc02_bell_lapadula_denial(system_env):
    """TC-02: User Alice (PUBLIC) attempts to download SECRET file; rejected No Read Up; audit DENY."""
    stub = system_env["stub"]
    audit_file = system_env["audit_file"]

    # 1. Charlie (SECRET) uploads a SECRET file
    charlie_token = create_token("charlie")
    stub.Upload(
        storage_pb2.UploadRequest(
            filename="top_secret_plan.txt",
            content=b"Top Secret Blueprint",
            owner="charlie",
            classification="SECRET",
        ),
        metadata=[("authorization", f"Bearer {charlie_token}")],
    )

    # 2. Alice (PUBLIC) attempts to download the SECRET file
    alice_token = create_token("alice")
    with pytest.raises(grpc.RpcError) as exc_info:
        stub.Download(
            storage_pb2.DownloadRequest(filename="top_secret_plan.txt"),
            metadata=[("authorization", f"Bearer {alice_token}")],
        )

    assert exc_info.value.code() == grpc.StatusCode.PERMISSION_DENIED
    assert "No Read Up" in exc_info.value.details()

    # 3. Verify audit log recorded DENY with reason "Bell-LaPadula: No Read Up"
    audit_lines = audit_file.read_text(encoding="utf-8").strip().splitlines()
    records = [json.loads(l) for l in audit_lines]
    denials = [
        r for r in records
        if r["result"] == "DENY"
        and r["username"] == "alice"
        and r["resource"] == "top_secret_plan.txt"
        and "No Read Up" in r.get("reason", "")
    ]
    assert len(denials) >= 1


# ============================================================================
# TC-03: SHA-256 INTEGRITY VIOLATION (TAMPERING DETECTION)
# ============================================================================
def test_tc03_sha256_integrity_tamper_detection(system_env):
    """TC-03: Modifying file directly on disk causes DATA_LOSS; Gateway does NOT fallback to backup."""
    stub = system_env["stub"]
    prim_dir = system_env["prim_dir"]

    # 1. Upload genuine file
    token = create_token("evan")
    auth_meta = [("authorization", f"Bearer {token}")]

    stub.Upload(
        storage_pb2.UploadRequest(
            filename="payroll.txt",
            content=b"Normal Payroll: Alice $1000",
            owner="evan",
            classification="CONFIDENTIAL",
        ),
        metadata=auth_meta,
    )

    # 2. Tamper directly on Primary disk without updating metadata
    file_path = prim_dir / "files" / "payroll.txt"
    file_path.write_bytes(b"TAMPERED Payroll: Attacker $9999999")

    # 3. Download request must trigger DATA_LOSS
    with pytest.raises(grpc.RpcError) as exc_info:
        stub.Download(
            storage_pb2.DownloadRequest(filename="payroll.txt"),
            metadata=auth_meta,
        )

    assert exc_info.value.code() == grpc.StatusCode.DATA_LOSS
    assert "Integrity check failed" in exc_info.value.details()


# ============================================================================
# TC-04: mTLS REJECTION
# ============================================================================
def test_tc04_mtls_rejection(system_env):
    """TC-04: Connections without valid client certificate are rejected at TLS handshake."""
    gw_port = system_env["gw_port"]

    # Scenario A: Insecure client connection to mTLS Gateway
    with grpc.insecure_channel(f"localhost:{gw_port}") as insecure_ch:
        stub = storage_pb2_grpc.SecureFileServiceStub(insecure_ch)
        with pytest.raises(grpc.RpcError) as exc_info:
            stub.Ping(storage_pb2.PingRequest(message="test"))
        assert exc_info.value.code() == grpc.StatusCode.UNAVAILABLE

    # Scenario B: Client with untrusted client certificate (Rogue CA)
    untrusted_creds = grpc.ssl_channel_credentials(
        root_certificates=(CERTS_DIR / "ca.crt").read_bytes(),
        private_key=(CERTS_DIR / "untrusted_client.key").read_bytes(),
        certificate_chain=(CERTS_DIR / "untrusted_client.crt").read_bytes(),
    )
    with grpc.secure_channel(f"localhost:{gw_port}", untrusted_creds) as untrusted_ch:
        stub = storage_pb2_grpc.SecureFileServiceStub(untrusted_ch)
        with pytest.raises(grpc.RpcError) as exc_info:
            stub.Ping(storage_pb2.PingRequest(message="test"))
        assert exc_info.value.code() == grpc.StatusCode.UNAVAILABLE


# ============================================================================
# TC-05: PRIMARY FAILOVER
# ============================================================================
def test_tc05_primary_failover(system_env):
    """TC-05: When Primary crashes, Gateway fails over to Backup for read/download."""
    stub = system_env["stub"]
    prim_server = system_env["prim_server"]
    bak_dir = system_env["bak_dir"]

    token = create_token("evan")
    auth_meta = [("authorization", f"Bearer {token}")]
    content = b"Critical document to test failover."

    # 1. Upload while both nodes are alive
    stub.Upload(
        storage_pb2.UploadRequest(
            filename="critical.txt",
            content=content,
            owner="evan",
            classification="CONFIDENTIAL",
        ),
        metadata=auth_meta,
    )
    assert (bak_dir / "files" / "critical.txt").exists()

    # 2. Stop Primary server (simulate node crash)
    prim_server.stop(grace=0)

    # 3. Download through Gateway -> Gateway falls back to Backup
    d_res = stub.Download(
        storage_pb2.DownloadRequest(filename="critical.txt"),
        metadata=auth_meta,
    )
    assert d_res.success is True
    assert d_res.content == content

    # 4. ListFiles also falls back to Backup
    l_res = stub.ListFiles(storage_pb2.ListFilesRequest(), metadata=auth_meta)
    filenames = [f.filename for f in l_res.files]
    assert "critical.txt" in filenames


# ============================================================================
# TC-06: DEPLOYMENT READINESS
# ============================================================================
def test_tc06_docker_deployment():
    """TC-06: Functional deployment readiness with up --build -d and end-to-end roundtrip (< 180s)."""
    start_time = time.time()

    # 1. Ensure certs exist
    assert (CERTS_DIR / "ca.crt").exists(), "Certificates must exist for deployment"

    try:
        # 2. Build and start containers with docker compose up --build -d
        up_cmd = subprocess.run(
            ["docker", "compose", "up", "--build", "-d"],
            cwd=str(PROJECT_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert up_cmd.returncode == 0, f"docker compose up --build -d failed: {up_cmd.stderr}"

        # 3. Functional readiness polling: Gateway + Primary + Backup + E2E Roundtrip
        client_creds = grpc.ssl_channel_credentials(
            root_certificates=(CERTS_DIR / "ca.crt").read_bytes(),
            private_key=(CERTS_DIR / "client.key").read_bytes(),
            certificate_chain=(CERTS_DIR / "client.crt").read_bytes(),
        )

        ready = False
        max_wait_seconds = 60
        poll_start = time.time()
        token = create_token("alice")
        auth_meta = [("authorization", f"Bearer {token}")]
        test_payload = b"Functional readiness payload verified"

        while time.time() - poll_start < max_wait_seconds:
            try:
                with grpc.secure_channel("127.0.0.1:50051", client_creds) as ch:
                    stub = storage_pb2_grpc.SecureFileServiceStub(ch)
                    # A. Verify Gateway Ping
                    p_res = stub.Ping(storage_pb2.PingRequest(message="tc06_ping"), timeout=2.0)
                    if not p_res.success:
                        time.sleep(1.0)
                        continue

                    # B. Perform real Upload through Gateway
                    attempt_filename = f"tc06_{int(time.time())}_{uuid.uuid4().hex[:6]}.txt"
                    up_res = stub.Upload(
                        storage_pb2.UploadRequest(
                            filename=attempt_filename,
                            content=test_payload,
                            owner="alice",
                            classification="PUBLIC",
                        ),
                        metadata=auth_meta,
                        timeout=4.0,
                    )
                    if not up_res.success:
                        time.sleep(1.0)
                        continue

                    # C. Perform real Download and verify bytes match
                    dl_res = stub.Download(
                        storage_pb2.DownloadRequest(filename=attempt_filename),
                        metadata=auth_meta,
                        timeout=4.0,
                    )
                    if dl_res.content == test_payload:
                        ready = True
                        break
            except Exception as poll_err:
                time.sleep(1.0)

        elapsed = time.time() - start_time
        assert ready is True, f"Cluster did not achieve functional readiness within {max_wait_seconds}s"
        assert elapsed < 180.0, f"Deployment exceeded 180s requirement (took {elapsed:.2f}s)"
        print(f"\n[TC-06] Functional deployment verified (build + gateway + replication roundtrip) in {elapsed:.2f}s (limit: 180s).")

    finally:
        # Cleanup WAJIB in finally:
        subprocess.run(["docker", "compose", "down", "-v"], cwd=str(PROJECT_ROOT), capture_output=True, encoding="utf-8", errors="replace")
