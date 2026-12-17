"""Static verification of the Kubernetes manifests in k8s/ (TC09).

These checks need no cluster: they parse the YAML and assert that the five
mandatory cloud controls are present and that no credential is committed.
"""
import ipaddress
import os
import re
from pathlib import Path

import pytest
from cryptography import x509

yaml = pytest.importorskip("yaml", reason="install requirements-dev.txt for manifest tests")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
K8S_DIR = PROJECT_ROOT / "k8s"
COMPONENTS = ("gateway", "storage-primary", "storage-backup")
SENSITIVE_ENV = re.compile(r"(secret|password|passwd|token|api[_-]?key|private[_-]?key)", re.I)


def load_all(paths):
    docs = []
    for path in paths:
        for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            if doc:
                docs.append(doc)
    return docs


@pytest.fixture(scope="module")
def applied_docs():
    """Manifests applied by `kubectl apply -f k8s/` (top-level files only)."""
    return load_all(sorted(K8S_DIR.glob("*.yaml")))


@pytest.fixture(scope="module")
def workloads(applied_docs):
    return {d["metadata"]["name"]: d for d in applied_docs if d["kind"] in ("Deployment", "StatefulSet")}


def pod_spec(workload):
    return workload["spec"]["template"]["spec"]


def test_three_components_are_deployed(workloads, applied_docs):
    assert set(COMPONENTS) <= set(workloads)
    services = {d["metadata"]["name"] for d in applied_docs if d["kind"] == "Service"}
    assert set(COMPONENTS) <= services


def test_every_component_has_dedicated_service_account(workloads, applied_docs):
    accounts = {d["metadata"]["name"] for d in applied_docs if d["kind"] == "ServiceAccount"}
    for name in COMPONENTS:
        spec = pod_spec(workloads[name])
        assert spec["serviceAccountName"] == name
        assert spec["serviceAccountName"] != "default"
        assert name in accounts
        assert spec["automountServiceAccountToken"] is False


def test_rbac_is_namespaced_and_least_privilege(applied_docs):
    kinds = {d["kind"] for d in applied_docs}
    assert "ClusterRole" not in kinds and "ClusterRoleBinding" not in kinds
    assert {"Role", "RoleBinding"} <= kinds
    for doc in applied_docs:
        if doc["kind"] == "RoleBinding":
            assert doc["roleRef"]["name"] != "cluster-admin"
            assert doc["roleRef"]["kind"] == "Role"
        if doc["kind"] == "Role":
            for rule in doc["rules"]:
                assert "*" not in rule.get("verbs", [])
                assert "*" not in rule.get("resources", [])
                assert "secrets" not in rule.get("resources", [])


def test_network_policies_default_deny_and_allow_lists(applied_docs):
    policies = {d["metadata"]["name"]: d["spec"] for d in applied_docs if d["kind"] == "NetworkPolicy"}
    deny = policies["default-deny-all"]
    assert deny["podSelector"] == {}
    assert set(deny["policyTypes"]) == {"Ingress", "Egress"}

    def peers(spec, direction):
        ports = {}
        for rule in spec.get(direction, []):
            for peer in rule.get("from", []) + rule.get("to", []):
                name = peer.get("podSelector", {}).get("matchLabels", {}).get("app.kubernetes.io/name")
                if name:
                    ports[name] = [p["port"] for p in rule["ports"]]
        return ports

    assert peers(policies["gateway-egress-to-storage"], "egress")["storage-primary"] == [50052]
    assert peers(policies["gateway-egress-to-storage"], "egress")["storage-backup"] == [50053]
    assert peers(policies["primary-egress-to-backup"], "egress")["storage-backup"] == [50053]
    assert peers(policies["primary-ingress-from-gateway"], "ingress")["gateway"] == [50052]
    backup_in = peers(policies["backup-ingress-from-primary-and-gateway"], "ingress")
    assert set(backup_in) == {"storage-primary", "gateway"}

    def has_kube_dns_egress(spec):
        for rule in spec.get("egress", []):
            ports = {(p["protocol"], p["port"]) for p in rule.get("ports", [])}
            for peer in rule.get("to", []):
                ns_match = peer.get("namespaceSelector", {}).get("matchLabels", {}).get("kubernetes.io/metadata.name")
                pod_match = peer.get("podSelector", {}).get("matchLabels", {}).get("k8s-app")
                if ns_match == "kube-system" and pod_match == "kube-dns" and {("UDP", 53), ("TCP", 53)} <= ports:
                    return True
        return False

    dns_policy = policies["allow-dns-egress"]
    assert has_kube_dns_egress(dns_policy), "allow-dns-egress must allow UDP/TCP 53 to kube-dns"
    dns_targets = set()
    for expr in dns_policy["podSelector"].get("matchExpressions", []):
        if expr.get("key") == "app.kubernetes.io/name" and expr.get("operator") == "In":
            dns_targets.update(expr.get("values", []))
    assert {"gateway", "storage-primary"} <= dns_targets

    client_egress = policies["client-egress-to-gateway"]
    assert client_egress["podSelector"]["matchLabels"]["secure-storage/role"] == "client"
    client_peers = peers(client_egress, "egress")
    assert client_peers == {"gateway": [50051]}
    assert has_kube_dns_egress(client_egress), "np-client must allow UDP/TCP 53 egress to kube-dns"

    # Nothing may be allowed from "anywhere": every rule needs a peer selector.
    for spec in policies.values():
        for rule in spec.get("ingress", []):
            assert rule.get("from"), "ingress rule without a peer selector allows all sources"


def test_grpc_workloads_use_native_dns_resolver(applied_docs):
    """Avoid gRPC c-ares IPv6 AAAA search-path stalls in IPv4-only Kubernetes clusters."""
    configs = {
        d["metadata"]["name"]: d["data"]
        for d in applied_docs
        if d["kind"] == "ConfigMap"
    }
    assert configs["gateway-config"].get("GRPC_DNS_RESOLVER") == "native"
    assert configs["storage-primary-config"].get("GRPC_DNS_RESOLVER") == "native"


def test_k8s_powershell_scripts_avoid_ps51_traps():
    """Verify demo-runner node count and TC07 port probe avoid PowerShell 5.1 pitfalls."""
    demo_script = (K8S_DIR / "scripts" / "demo-runner.ps1").read_text(encoding="utf-8")
    assert '{`n}' not in demo_script and '{"`n"}' not in demo_script
    assert "custom-columns=NODE:.spec.nodeName --no-headers" in demo_script

    tc07_script = (K8S_DIR / "scripts" / "test-tc07-networkpolicy.ps1").read_text(encoding="utf-8")
    assert "storage-backup" in tc07_script
    assert "50053" in tc07_script
    assert "$ErrorActionPreference = 'Continue'" in tc07_script


def test_security_context_hardening(workloads):
    for name in COMPONENTS:
        spec = pod_spec(workloads[name])
        pod_ctx = spec["securityContext"]
        assert pod_ctx["runAsNonRoot"] is True
        assert pod_ctx["runAsUser"] != 0
        assert pod_ctx["seccompProfile"]["type"] == "RuntimeDefault"
        for container in spec["containers"]:
            ctx = container["securityContext"]
            assert ctx["allowPrivilegeEscalation"] is False
            assert ctx["readOnlyRootFilesystem"] is True
            assert ctx["capabilities"]["drop"] == ["ALL"]
            assert not ctx.get("privileged")
            res = container["resources"]
            assert res["requests"]["cpu"] and res["requests"]["memory"]
            assert res["limits"]["cpu"] and res["limits"]["memory"]


def test_namespace_enforces_restricted_pod_security(applied_docs):
    ns = next(d for d in applied_docs if d["kind"] == "Namespace")
    assert ns["metadata"]["labels"]["pod-security.kubernetes.io/enforce"] == "restricted"


def test_no_plaintext_credentials_in_env(workloads, applied_docs):
    for workload in workloads.values():
        for container in pod_spec(workload)["containers"]:
            for env in container.get("env", []):
                if SENSITIVE_ENV.search(env["name"]):
                    assert "value" not in env, f"{env['name']} is set inline"
                    assert "secretKeyRef" in env["valueFrom"]
    for doc in applied_docs:
        if doc["kind"] == "ConfigMap":
            for key in doc.get("data", {}):
                assert not SENSITIVE_ENV.search(key), f"credential-like key {key} in ConfigMap"


def test_no_secret_object_or_key_material_is_committed(applied_docs):
    assert all(d["kind"] != "Secret" for d in applied_docs)
    for path in K8S_DIR.rglob("*"):
        if path.is_file() and path.suffix in (".yaml", ".yml", ".ps1"):
            text = path.read_text(encoding="utf-8")
            assert "PRIVATE KEY-----" not in text, f"private key material in {path.name}"
    example = load_all([K8S_DIR / "secrets" / "secret.example.yaml"])
    for doc in example:
        for value in doc["stringData"].values():
            assert value.startswith("REPLACE_ME"), "secret.example.yaml must hold placeholders only"


def test_gateway_exposes_structured_audit_stream(workloads, applied_docs):
    spec = pod_spec(workloads["gateway"])
    assert "audit-tail" in {c["name"] for c in spec["containers"]}
    config = next(d for d in applied_docs if d["kind"] == "ConfigMap" and d["metadata"]["name"] == "gateway-config")
    assert config["data"]["AUDIT_LOG_FILE"] == "/app/logs/audit.jsonl"
    # mTLS material and JWT secret must come from Secrets.
    volumes = {v["name"]: v for v in spec["volumes"]}
    assert volumes["mtls"]["secret"]["secretName"] == "gateway-mtls"


def test_storage_nodes_persist_data(workloads):
    for name in ("storage-primary", "storage-backup"):
        assert workloads[name]["kind"] == "StatefulSet"
        assert workloads[name]["spec"]["volumeClaimTemplates"]


def test_secret_volumes_readable_by_non_root_pods(workloads):
    """Secret volumes ignore fsGroup and stay root:root; non-root pods need o+r (e.g. 0444)."""
    for name in COMPONENTS:
        spec = pod_spec(workloads[name])
        pod_ctx = spec.get("securityContext", {})
        run_as_group = pod_ctx.get("runAsGroup", 0)
        supp_groups = pod_ctx.get("supplementalGroups", [])
        in_root_group = (run_as_group == 0) or (0 in supp_groups)
        for vol in spec.get("volumes", []):
            secret_spec = vol.get("secret")
            if secret_spec and not in_root_group:
                # Kubernetes defaults to 0644 (420) when defaultMode is omitted.
                mode = secret_spec.get("defaultMode", 0o644)
                assert (mode & 0o004) != 0, (
                    f"{name} secret volume '{vol['name']}' has defaultMode={oct(mode)}; "
                    "non-root UID/GID cannot read root:root Secret files without o+r (0444)"
                )


def test_runtime_write_paths_are_mounted_and_writable(workloads, applied_docs):
    """Every runtime write directory (/app/logs, DATA_DIR, /tmp) must be writable under readOnlyRootFilesystem."""
    configs = {
        d["metadata"]["name"]: d["data"]
        for d in applied_docs
        if d["kind"] == "ConfigMap"
    }
    expected_mounts = {
        "gateway": ("gateway", "gateway-config", ["/app/logs", "/tmp"]),
        "storage-primary": ("storage", "storage-primary-config", ["/app/data/primary", "/tmp"]),
        "storage-backup": ("storage", "storage-backup-config", ["/app/data/backup", "/tmp"]),
    }

    for comp, (container_name, cfg_name, required_dirs) in expected_mounts.items():
        spec = pod_spec(workloads[comp])
        pod_ctx = spec["securityContext"]
        assert pod_ctx["fsGroup"] == pod_ctx["runAsUser"] == pod_ctx["runAsGroup"]

        cfg = configs[cfg_name]
        assert cfg.get("PYTHONDONTWRITEBYTECODE") == "1"
        assert cfg.get("HOME") == "/tmp"
        assert cfg.get("TMPDIR") == "/tmp"

        container = next(c for c in spec["containers"] if c["name"] == container_name)
        writable_mounts = {
            m["mountPath"]: m
            for m in container.get("volumeMounts", [])
            if not m.get("readOnly", False)
        }
        for path in required_dirs:
            assert path in writable_mounts, f"{comp}/{container_name} missing writable mount at {path}"


def test_mtls_server_certificates_include_cluster_sans(tmp_path):
    """Gateway, storage-primary, and storage-backup server certs must carry full K8s DNS SANs."""
    from scripts.generate_certs import generate_all_certs

    generate_all_certs(tmp_path)

    expected_services = ("gateway", "storage-primary", "storage-backup")
    for svc in expected_services:
        crt_path = tmp_path / f"{svc}.crt"
        key_path = tmp_path / f"{svc}.key"
        assert crt_path.exists(), f"Missing server certificate: {crt_path.name}"
        assert key_path.exists(), f"Missing server private key: {key_path.name}"

        cert = x509.load_pem_x509_certificate(crt_path.read_bytes())
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        dns_names = set(san.get_values_for_type(x509.DNSName))
        ip_addrs = set(san.get_values_for_type(x509.IPAddress))

        required_dns = {
            "localhost",
            svc,
            f"{svc}.secure-storage.svc.cluster.local",
            f"{svc}.uas-dcsm.svc.cluster.local",
        }
        assert required_dns <= dns_names, f"{svc}.crt missing DNS SANs: {required_dns - dns_names}"
        assert ipaddress.IPv4Address("127.0.0.1") in ip_addrs


def test_safe_default_test_ports_avoid_windows_excluded_range():
    """Default test ports must use 59070-59072 across conftest, client config, and .env.example."""
    from client.config import ClientConfig

    assert os.environ.get("TEST_PRIMARY_PORT") == "59070"
    assert os.environ.get("TEST_BACKUP_PORT") == "59071"
    assert os.environ.get("TEST_GATEWAY_PORT") == "59072"

    assert ClientConfig.TEST_PRIMARY_PORT == 59070
    assert ClientConfig.TEST_BACKUP_PORT == 59071
    assert ClientConfig.TEST_GATEWAY_PORT == 59072

    env_example = (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8")
    assert "TEST_PRIMARY_PORT=59070" in env_example
    assert "TEST_BACKUP_PORT=59071" in env_example
    assert "TEST_GATEWAY_PORT=59072" in env_example
    assert "50070" not in env_example
    assert "50071" not in env_example
    assert "50072" not in env_example
