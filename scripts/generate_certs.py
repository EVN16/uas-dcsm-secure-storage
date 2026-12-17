#!/usr/bin/env python3
"""Generate mTLS certificates for Root CA, cluster services, and clients using cryptography."""

import datetime
import ipaddress
from pathlib import Path
from typing import Iterable, Sequence

from cryptography import x509
from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa

DEFAULT_CLUSTER_NAMESPACES = ("secure-storage", "uas-dcsm")


def generate_private_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def write_key(key: rsa.RSAPrivateKey, path: Path):
    path.write_bytes(
        key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption(),
        )
    )


def write_cert(cert: x509.Certificate, path: Path):
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def _build_service_sans(
    service_name: str,
    namespaces: Iterable[str],
    extra_dns: Sequence[str] = (),
) -> list[x509.GeneralName]:
    dns_entries = ["localhost", service_name, *extra_dns]
    for ns in namespaces:
        dns_entries.extend([
            f"{service_name}.{ns}",
            f"{service_name}.{ns}.svc",
            f"{service_name}.{ns}.svc.cluster.local",
        ])

    # Preserve order while removing duplicates.
    seen = set()
    unique_dns = []
    for name in dns_entries:
        if name not in seen:
            seen.add(name)
            unique_dns.append(name)

    sans: list[x509.GeneralName] = [x509.DNSName(d) for d in unique_dns]
    sans.append(x509.IPAddress(ipaddress.IPv4Address("127.0.0.1")))
    sans.append(x509.IPAddress(ipaddress.IPv6Address("::1")))
    return sans


def _issue_server_cert(
    ca_key: rsa.RSAPrivateKey,
    ca_name: x509.Name,
    common_name: str,
    organization: str,
    sans: Sequence[x509.GeneralName],
    now: datetime.datetime,
    expires: datetime.datetime,
) -> tuple[rsa.RSAPrivateKey, x509.Certificate]:
    key = generate_private_key()
    subject = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "ID"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, organization),
        x509.NameAttribute(NameOID.COMMON_NAME, common_name),
    ])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(expires)
        .add_extension(
            x509.BasicConstraints(ca=False, path_length=None),
            critical=True,
        )
        .add_extension(
            x509.SubjectAlternativeName(list(sans)),
            critical=False,
        )
        .add_extension(
            x509.ExtendedKeyUsage([
                ExtendedKeyUsageOID.SERVER_AUTH,
                ExtendedKeyUsageOID.CLIENT_AUTH,
            ]),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    return key, cert


def generate_all_certs(
    certs_dir: Path,
    namespaces: Iterable[str] = DEFAULT_CLUSTER_NAMESPACES,
):
    certs_dir.mkdir(parents=True, exist_ok=True)
    ns_list = tuple(namespaces)

    now = datetime.datetime.now(datetime.timezone.utc)
    one_year = now + datetime.timedelta(days=365)

    print("Generating Root CA...")
    ca_key = generate_private_key()
    ca_name = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "ID"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Secure Storage CA"),
        x509.NameAttribute(NameOID.COMMON_NAME, "SecureStorage Root CA"),
    ])

    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(one_year)
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=None),
            critical=True,
        )
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .sign(ca_key, hashes.SHA256())
    )

    write_key(ca_key, certs_dir / "ca.key")
    write_cert(ca_cert, certs_dir / "ca.crt")

    services = [
        ("gateway", "Secure Storage Gateway", ("storage.lab.local",)),
        ("storage-primary", "Secure Storage Primary", ("primary", "storage-primary-0.storage-primary")),
        ("storage-backup", "Secure Storage Backup", ("backup", "storage-backup-0.storage-backup")),
    ]

    for svc, org, extra_dns in services:
        sans = _build_service_sans(svc, ns_list, extra_dns=extra_dns)
        print(f"Generating {svc} server certificate with cluster SANs ({', '.join(ns_list)})...")
        svc_key, svc_cert = _issue_server_cert(
            ca_key=ca_key,
            ca_name=ca_name,
            common_name=svc,
            organization=org,
            sans=sans,
            now=now,
            expires=one_year,
        )
        write_key(svc_key, certs_dir / f"{svc}.key")
        write_cert(svc_cert, certs_dir / f"{svc}.crt")

    print("Generating Trusted Client certificate...")
    client_key = generate_private_key()
    client_name = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "ID"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Secure Storage Client"),
        x509.NameAttribute(NameOID.COMMON_NAME, "client"),
    ])

    client_cert = (
        x509.CertificateBuilder()
        .subject_name(client_name)
        .issuer_name(ca_name)
        .public_key(client_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(one_year)
        .add_extension(
            x509.BasicConstraints(ca=False, path_length=None),
            critical=True,
        )
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )

    write_key(client_key, certs_dir / "client.key")
    write_cert(client_cert, certs_dir / "client.crt")

    # Untrusted client certificate signed by a separate Rogue CA for TC-04 mTLS rejection tests.
    print("Generating Untrusted Client certificate (for TC-04 testing)...")
    rogue_ca_key = generate_private_key()
    rogue_ca_name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "Untrusted Rogue CA"),
    ])
    untrusted_client_key = generate_private_key()
    untrusted_client_name = x509.Name([
        x509.NameAttribute(NameOID.COMMON_NAME, "untrusted-client"),
    ])
    untrusted_client_cert = (
        x509.CertificateBuilder()
        .subject_name(untrusted_client_name)
        .issuer_name(rogue_ca_name)
        .public_key(untrusted_client_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(one_year)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(rogue_ca_key, hashes.SHA256())
    )

    write_key(untrusted_client_key, certs_dir / "untrusted_client.key")
    write_cert(untrusted_client_cert, certs_dir / "untrusted_client.crt")

    print(f"All certificates successfully generated in: {certs_dir.resolve()}")


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parent.parent
    certs_path = project_root / "certs"
    generate_all_certs(certs_path)
