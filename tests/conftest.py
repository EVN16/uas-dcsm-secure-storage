import os
import pytest

DEFAULT_TEST_PRIMARY_PORT = 59070
DEFAULT_TEST_BACKUP_PORT = 59071
DEFAULT_TEST_GATEWAY_PORT = 59072


@pytest.fixture(autouse=True)
def configure_test_environment():
    # Ensure test environment has JWT secret and safe Windows test ports (59070-59072).
    defaults = {
        "JWT_SECRET": "test_secret_for_automated_regression_testing_32bytes!",
        "TEST_STANDALONE": "true",
        "TEST_PRIMARY_PORT": str(DEFAULT_TEST_PRIMARY_PORT),
        "TEST_BACKUP_PORT": str(DEFAULT_TEST_BACKUP_PORT),
        "TEST_GATEWAY_PORT": str(DEFAULT_TEST_GATEWAY_PORT),
    }
    originals = {k: os.environ.get(k) for k in defaults}

    for key, val in defaults.items():
        cur = originals[key]
        if cur is None or (key == "JWT_SECRET" and cur == "CHANGE_ME"):
            os.environ[key] = val

    yield

    for key, orig in originals.items():
        if orig is not None:
            os.environ[key] = orig
        else:
            os.environ.pop(key, None)


@pytest.fixture(autouse=True, scope="session")
def ensure_certificates():
    from pathlib import Path
    from cryptography import x509
    from scripts.generate_certs import generate_all_certs

    project_root = Path(__file__).resolve().parent.parent
    certs_dir = project_root / "certs"
    required = [
        "ca.crt", "ca.key",
        "gateway.crt", "gateway.key",
        "storage-primary.crt", "storage-primary.key",
        "storage-backup.crt", "storage-backup.key",
        "client.crt", "client.key",
        "untrusted_client.crt", "untrusted_client.key",
    ]

    needs_regen = not all((certs_dir / f).exists() for f in required)
    if not needs_regen:
        try:
            cert = x509.load_pem_x509_certificate((certs_dir / "gateway.crt").read_bytes())
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            dns_names = set(san.get_values_for_type(x509.DNSName))
            if "gateway.secure-storage.svc.cluster.local" not in dns_names:
                needs_regen = True
        except Exception:
            needs_regen = True

    if needs_regen:
        generate_all_certs(certs_dir)

