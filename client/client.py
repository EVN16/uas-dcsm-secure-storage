import argparse
import sys
import os
from pathlib import Path
from typing import Optional, List, Tuple
import grpc

from proto import storage_pb2, storage_pb2_grpc
from client.config import ClientConfig


def get_channel(
    target: Optional[str] = None,
    enable_mtls: Optional[bool] = None,
    ca_cert_path: Optional[str] = None,
    client_cert_path: Optional[str] = None,
    client_key_path: Optional[str] = None,
):
    """Create a gRPC channel to the target server (mTLS or insecure)."""
    target = target or ClientConfig.DEFAULT_GATEWAY_ADDRESS

    project_root = Path(__file__).resolve().parent.parent
    certs_dir = Path(os.getenv("CERTS_DIR", project_root / "certs"))

    if enable_mtls is None:
        # Auto-enable mTLS for Gateway connections if certificates exist.
        # Direct Storage connections (port 50052, 50053, or internal) remain insecure unless specified.
        is_direct_storage = ":50052" in target or ":50053" in target
        enable_mtls = (not is_direct_storage) and (certs_dir / "ca.crt").exists() and (certs_dir / "client.crt").exists()

    if enable_mtls:
        ca_file = Path(ca_cert_path) if ca_cert_path else (certs_dir / "ca.crt")
        crt_file = Path(client_cert_path) if client_cert_path else (certs_dir / "client.crt")
        key_file = Path(client_key_path) if client_key_path else (certs_dir / "client.key")

        if not (ca_file.exists() and crt_file.exists() and key_file.exists()):
            raise FileNotFoundError(f"mTLS certificate files missing: {ca_file}, {crt_file}, {key_file}")

        creds = grpc.ssl_channel_credentials(
            root_certificates=ca_file.read_bytes(),
            private_key=key_file.read_bytes(),
            certificate_chain=crt_file.read_bytes(),
        )
        return grpc.secure_channel(target, creds)
    else:
        return grpc.insecure_channel(target)


def get_auth_metadata(user: Optional[str] = None, token: Optional[str] = None) -> List[Tuple[str, str]]:
    """Resolve JWT token from CLI argument or JWT_TOKEN env var (no auto-minting)."""
    resolved_token = token or os.getenv("JWT_TOKEN")
    if resolved_token:
        return [("authorization", f"Bearer {resolved_token.strip()}")]
    return []


def ping_server(
    target: Optional[str] = None,
    message: str = "Hello Storage",
    enable_mtls: Optional[bool] = None,
    timeout: float = 3.0,
):
    """Send a Ping request to the target gRPC server (Gateway or Storage)."""
    target = target or ClientConfig.DEFAULT_GATEWAY_ADDRESS
    try:
        with get_channel(target, enable_mtls=enable_mtls) as channel:
            stub = storage_pb2_grpc.SecureFileServiceStub(channel)
            request = storage_pb2.PingRequest(message=message)
            response = stub.Ping(request, timeout=timeout)
            print(f"Success : {response.success}")
            print(f"Message : {response.message}")
            print(f"Node    : {response.node}")
            return response
    except grpc.RpcError as e:
        _handle_rpc_error(e, target)
        return None
    except Exception as e:
        print(f"[ERROR] Unexpected error: {e}")
        return None


def upload_file(
    file_path: str,
    classification: str = "PUBLIC",
    user: Optional[str] = "alice",
    token: Optional[str] = None,
    target: Optional[str] = None,
    enable_mtls: Optional[bool] = None,
    timeout: float = 5.0,
):
    """Upload a local file to the storage system via Gateway."""
    target = target or ClientConfig.DEFAULT_GATEWAY_ADDRESS
    p = Path(file_path)
    if not p.exists() or not p.is_file():
        print(f"[ERROR] Local file '{file_path}' does not exist.")
        return None

    filename = p.name
    content = p.read_bytes()
    metadata = get_auth_metadata(user=user, token=token)

    try:
        with get_channel(target, enable_mtls=enable_mtls) as channel:
            stub = storage_pb2_grpc.SecureFileServiceStub(channel)
            request = storage_pb2.UploadRequest(
                filename=filename,
                content=content,
                owner=user or "anonymous",
                classification=classification.upper(),
            )
            response = stub.Upload(request, metadata=metadata, timeout=timeout)
            print(f"Success        : {response.success}")
            print(f"Message        : {response.message}")
            print(f"File ID        : {response.metadata.file_id}")
            print(f"Filename       : {response.metadata.filename}")
            print(f"Owner          : {response.metadata.owner}")
            print(f"Classification : {response.metadata.classification}")
            print(f"SHA-256        : {response.metadata.sha256}")
            print(f"Size           : {response.metadata.size} bytes")
            return response
    except grpc.RpcError as e:
        _handle_rpc_error(e, target)
        return None


def download_file(
    filename: str,
    output_path: Optional[str] = None,
    user: Optional[str] = "alice",
    token: Optional[str] = None,
    target: Optional[str] = None,
    enable_mtls: Optional[bool] = None,
    timeout: float = 5.0,
):
    """Download a file from the storage system via Gateway."""
    target = target or ClientConfig.DEFAULT_GATEWAY_ADDRESS
    metadata = get_auth_metadata(user=user, token=token)

    try:
        with get_channel(target, enable_mtls=enable_mtls) as channel:
            stub = storage_pb2_grpc.SecureFileServiceStub(channel)
            request = storage_pb2.DownloadRequest(filename=filename)
            response = stub.Download(request, metadata=metadata, timeout=timeout)

            save_dest = Path(output_path) if output_path else Path(filename)
            save_dest.write_bytes(response.content)

            print(f"Success        : {response.success}")
            print(f"Message        : {response.message}")
            print(f"Saved to       : {save_dest.resolve()}")
            print(f"File ID        : {response.metadata.file_id}")
            print(f"Filename       : {response.metadata.filename}")
            print(f"Owner          : {response.metadata.owner}")
            print(f"Classification : {response.metadata.classification}")
            print(f"SHA-256        : {response.metadata.sha256}")
            print(f"Size           : {response.metadata.size} bytes")
            return response
    except grpc.RpcError as e:
        _handle_rpc_error(e, target)
        return None


def list_files(
    user: Optional[str] = "alice",
    token: Optional[str] = None,
    target: Optional[str] = None,
    enable_mtls: Optional[bool] = None,
    timeout: float = 5.0,
):
    """List all accessible files via Gateway."""
    target = target or ClientConfig.DEFAULT_GATEWAY_ADDRESS
    metadata = get_auth_metadata(user=user, token=token)

    try:
        with get_channel(target, enable_mtls=enable_mtls) as channel:
            stub = storage_pb2_grpc.SecureFileServiceStub(channel)
            request = storage_pb2.ListFilesRequest()
            response = stub.ListFiles(request, metadata=metadata, timeout=timeout)

            print(f"{'FILENAME':<25} {'OWNER':<12} {'CLASSIFICATION':<15} {'SIZE':<10} {'SHA-256':<20}")
            print("-" * 85)
            for f in response.files:
                sha_short = f"{f.sha256[:16]}..." if len(f.sha256) > 16 else f.sha256
                print(f"{f.filename:<25} {f.owner:<12} {f.classification:<15} {f.size:<10} {sha_short:<20}")
            print(f"\nTotal accessible files: {len(response.files)}")
            return response
    except grpc.RpcError as e:
        _handle_rpc_error(e, target)
        return None


def delete_file(
    filename: str,
    user: Optional[str] = "alice",
    token: Optional[str] = None,
    target: Optional[str] = None,
    enable_mtls: Optional[bool] = None,
    timeout: float = 5.0,
):
    """Delete a file via Gateway."""
    target = target or ClientConfig.DEFAULT_GATEWAY_ADDRESS
    metadata = get_auth_metadata(user=user, token=token)

    try:
        with get_channel(target, enable_mtls=enable_mtls) as channel:
            stub = storage_pb2_grpc.SecureFileServiceStub(channel)
            request = storage_pb2.DeleteRequest(filename=filename)
            response = stub.Delete(request, metadata=metadata, timeout=timeout)
            print(f"Success : {response.success}")
            print(f"Message : {response.message}")
            return response
    except grpc.RpcError as e:
        _handle_rpc_error(e, target)
        return None


def _handle_rpc_error(e: grpc.RpcError, target: str):
    """Helper to cleanly format and log gRPC errors without traceback."""
    status_code = e.code()
    details = e.details()

    if status_code == grpc.StatusCode.UNAVAILABLE:
        print(f"[ERROR] Server at '{target}' is UNAVAILABLE or TLS handshake failed: {details}")
    elif status_code == grpc.StatusCode.UNAUTHENTICATED:
        print(f"[ERROR] Authentication Failed (UNAUTHENTICATED): {details}")
    elif status_code == grpc.StatusCode.PERMISSION_DENIED:
        print(f"[ERROR] Access Denied (PERMISSION_DENIED): {details}")
    elif status_code == grpc.StatusCode.NOT_FOUND:
        print(f"[ERROR] Not Found (NOT_FOUND): {details}")
    elif status_code == grpc.StatusCode.INVALID_ARGUMENT:
        print(f"[ERROR] Invalid Argument (INVALID_ARGUMENT): {details}")
    elif status_code == grpc.StatusCode.DATA_LOSS:
        print(f"[ERROR] Integrity Error (DATA_LOSS): {details}")
    else:
        print(f"[ERROR] gRPC error ({status_code.name}): {details}")


def main():
    parser = argparse.ArgumentParser(description="Secure Distributed Storage System - Client CLI")
    subparsers = parser.add_subparsers(dest="command", help="Command to execute")

    # Common options
    common_parser = argparse.ArgumentParser(add_help=False)
    common_parser.add_argument("--target", default=ClientConfig.DEFAULT_GATEWAY_ADDRESS)
    common_parser.add_argument("--no-mtls", action="store_true", help="Disable mTLS (insecure)")
    common_parser.add_argument("--user", default="alice", help="Demo user (alice/evan/charlie/admin)")
    common_parser.add_argument("--token", default=None, help="Raw JWT token override")

    # ping
    ping_parser = subparsers.add_parser("ping", parents=[common_parser], help="Send ping to server")
    ping_parser.add_argument("--message", default="Hello Gateway")

    # upload
    upload_parser = subparsers.add_parser("upload", parents=[common_parser], help="Upload file")
    upload_parser.add_argument("filepath", help="Path to local file to upload")
    upload_parser.add_argument("classification", nargs="?", default="PUBLIC", choices=["PUBLIC", "CONFIDENTIAL", "SECRET"])

    # download
    download_parser = subparsers.add_parser("download", parents=[common_parser], help="Download file")
    download_parser.add_argument("filename", help="Name of the file to download")
    download_parser.add_argument("output", nargs="?", default=None, help="Local output destination path")

    # list
    subparsers.add_parser("list", parents=[common_parser], help="List accessible files")

    # delete
    delete_parser = subparsers.add_parser("delete", parents=[common_parser], help="Delete a file")
    delete_parser.add_argument("filename", help="Name of file to delete")

    args = parser.parse_args()

    enable_mtls = not getattr(args, "no_mtls", False)
    target = getattr(args, "target", ClientConfig.DEFAULT_GATEWAY_ADDRESS)
    user = getattr(args, "user", "alice")
    token = getattr(args, "token", None)

    if args.command in ("upload", "download", "list", "delete"):
        resolved_token = token or os.getenv("JWT_TOKEN")
        if not resolved_token:
            print("[ERROR] Authentication required: No JWT token provided.")
            print("Client cannot self-mint tokens. Please provide a valid token via --token or JWT_TOKEN environment variable.")
            print(f"Hint: An operator can issue a token using: python -m scripts.generate_token {user}")
            sys.exit(1)

    if args.command == "ping":
        res = ping_server(target=target, message=args.message, enable_mtls=enable_mtls)
    elif args.command == "upload":
        res = upload_file(args.filepath, classification=args.classification, user=user, token=token, target=target, enable_mtls=enable_mtls)
    elif args.command == "download":
        res = download_file(args.filename, output_path=args.output, user=user, token=token, target=target, enable_mtls=enable_mtls)
    elif args.command == "list":
        res = list_files(user=user, token=token, target=target, enable_mtls=enable_mtls)
    elif args.command == "delete":
        res = delete_file(args.filename, user=user, token=token, target=target, enable_mtls=enable_mtls)
    else:
        parser.print_help()
        sys.exit(0)

    if res is None:
        sys.exit(1)


if __name__ == "__main__":
    main()
