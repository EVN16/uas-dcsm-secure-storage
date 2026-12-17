import os
import sys
import logging
from concurrent import futures
from pathlib import Path
from typing import Optional
import grpc

from proto import storage_pb2, storage_pb2_grpc
from gateway.auth import extract_jwt_from_context, get_jwt_secret
from gateway.security import is_rbac_allowed, is_bell_lapadula_allowed
from gateway.audit import AuditLogger

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] [GATEWAY] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("GatewayServer")


class GatewayServiceServicer(storage_pb2_grpc.SecureFileServiceServicer):
    """API Gateway acting as security enforcement point and request router."""

    def __init__(
        self,
        primary_address: str,
        backup_address: Optional[str] = None,
        audit_log_path: Optional[str] = None,
        jwt_secret: Optional[str] = None,
    ):
        self.primary_address = primary_address
        self.backup_address = backup_address
        self.jwt_secret = jwt_secret or get_jwt_secret()
        self.audit = AuditLogger(audit_log_path)

    def _get_primary_stub(self) -> storage_pb2_grpc.SecureFileServiceStub:
        channel = grpc.insecure_channel(self.primary_address)
        return storage_pb2_grpc.SecureFileServiceStub(channel)

    def _get_backup_stub(self) -> Optional[storage_pb2_grpc.SecureFileServiceStub]:
        if not self.backup_address:
            return None
        channel = grpc.insecure_channel(self.backup_address)
        return storage_pb2_grpc.SecureFileServiceStub(channel)

    def Ping(self, request, context):
        logger.info(f"Ping received: '{request.message}'")
        return storage_pb2.PingResponse(
            success=True,
            message=f"PONG from Gateway: {request.message}",
            node="gateway",
        )

    def Upload(self, request, context):
        logger.info(f"Upload request received for '{request.filename}'")

        # 1. JWT Authentication
        try:
            claims = extract_jwt_from_context(context, secret=self.jwt_secret)
        except ValueError as auth_err:
            logger.warning(f"Authentication failed for upload '{request.filename}': {auth_err}")
            self.audit.log_event(
                username="anonymous",
                action="UPLOAD",
                resource=request.filename,
                classification=request.classification,
                result="DENY",
                reason=str(auth_err),
            )
            context.abort(grpc.StatusCode.UNAUTHENTICATED, str(auth_err))

        username = claims["sub"]
        role = claims["role"]
        clearance = claims["clearance"]

        # 2. RBAC Authorization
        allowed, reason = is_rbac_allowed(role, "UPLOAD", owner=username, username=username)
        if not allowed:
            logger.warning(f"RBAC denial for user '{username}': {reason}")
            self.audit.log_event(
                username=username,
                action="UPLOAD",
                resource=request.filename,
                classification=request.classification,
                result="DENY",
                reason=reason,
            )
            context.abort(grpc.StatusCode.PERMISSION_DENIED, reason)

        # 3. Bell-LaPadula MAC (No Write Down)
        allowed, reason = is_bell_lapadula_allowed("UPLOAD", clearance, request.classification)
        if not allowed:
            logger.warning(f"Bell-LaPadula denial for user '{username}': {reason}")
            self.audit.log_event(
                username=username,
                action="UPLOAD",
                resource=request.filename,
                classification=request.classification,
                result="DENY",
                reason=reason,
            )
            context.abort(grpc.StatusCode.PERMISSION_DENIED, reason)

        # 4. Forward to Primary Storage with verified owner identity
        forward_req = storage_pb2.UploadRequest(
            filename=request.filename,
            content=request.content,
            owner=username,
            classification=request.classification.upper(),
        )

        try:
            stub = self._get_primary_stub()
            response = stub.Upload(forward_req, timeout=5.0)

            self.audit.log_event(
                username=username,
                action="UPLOAD",
                resource=request.filename,
                classification=request.classification,
                result="ALLOW",
            )
            logger.info(f"Upload of '{request.filename}' successful by '{username}' [{request.classification}]")
            return response
        except grpc.RpcError as e:
            logger.error(f"Primary storage error during upload: {e.code().name} - {e.details()}")
            self.audit.log_event(
                username=username,
                action="UPLOAD",
                resource=request.filename,
                classification=request.classification,
                result="ERROR",
                reason=f"Storage error ({e.code().name}): {e.details()}",
            )
            context.abort(e.code(), e.details())

    def Download(self, request, context):
        logger.info(f"Download request received for '{request.filename}'")

        # 1. JWT Authentication
        try:
            claims = extract_jwt_from_context(context, secret=self.jwt_secret)
        except ValueError as auth_err:
            logger.warning(f"Authentication failed for download '{request.filename}': {auth_err}")
            self.audit.log_event(
                username="anonymous",
                action="DOWNLOAD",
                resource=request.filename,
                classification="UNKNOWN",
                result="DENY",
                reason=str(auth_err),
            )
            context.abort(grpc.StatusCode.UNAUTHENTICATED, str(auth_err))

        username = claims["sub"]
        role = claims["role"]
        clearance = claims["clearance"]

        # 2. RBAC Authorization
        allowed, reason = is_rbac_allowed(role, "DOWNLOAD")
        if not allowed:
            logger.warning(f"RBAC denial for user '{username}': {reason}")
            self.audit.log_event(
                username=username,
                action="DOWNLOAD",
                resource=request.filename,
                classification="UNKNOWN",
                result="DENY",
                reason=reason,
            )
            context.abort(grpc.StatusCode.PERMISSION_DENIED, reason)

        # 3. F08: Metadata-Only Authorization Check BEFORE fetching content bytes
        meta_req = storage_pb2.GetFileMetadataRequest(filename=request.filename)
        meta_res = None
        target_node = "primary"

        try:
            p_stub = self._get_primary_stub()
            meta_res = p_stub.GetFileMetadata(meta_req, timeout=3.0)
        except grpc.RpcError as e:
            if e.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED) and self.backup_address:
                logger.warning("Primary unavailable, trying backup...")
                try:
                    b_stub = self._get_backup_stub()
                    meta_res = b_stub.GetFileMetadata(meta_req, timeout=3.0)
                    target_node = "backup"
                except grpc.RpcError as bak_err:
                    self.audit.log_event(
                        username=username,
                        action="DOWNLOAD",
                        resource=request.filename,
                        classification="UNKNOWN",
                        result="ERROR",
                        reason=f"Storage unavailable on primary and backup: {bak_err.details()}",
                    )
                    context.abort(bak_err.code(), bak_err.details())
            else:
                self.audit.log_event(
                    username=username,
                    action="DOWNLOAD",
                    resource=request.filename,
                    classification="UNKNOWN",
                    result="ERROR",
                    reason=f"Metadata lookup failed ({e.code().name}): {e.details()}",
                )
                context.abort(e.code(), e.details())

        file_classification = meta_res.metadata.classification
        authorized_file_id = meta_res.metadata.file_id

        # 4. Bell-LaPadula MAC Enforcement (No Read Up) on Metadata
        allowed, reason = is_bell_lapadula_allowed("DOWNLOAD", clearance, file_classification)
        if not allowed:
            logger.warning(f"Bell-LaPadula denial for '{username}' reading '{request.filename}' [{file_classification}]: {reason}")
            self.audit.log_event(
                username=username,
                action="DOWNLOAD",
                resource=request.filename,
                classification=file_classification,
                result="DENY",
                reason=reason,
            )
            # CRITICAL (F08): Stop immediately! Do NOT fetch file bytes from storage!
            context.abort(grpc.StatusCode.PERMISSION_DENIED, reason)

        # 5. Only if BLP allowed, fetch content bytes from authorized target node
        # F02: Bind authorized file_id to prevent race (TOCTOU) with delete/recreate
        bound_request = storage_pb2.DownloadRequest(
            filename=request.filename,
            expected_file_id=authorized_file_id,
        )
        response = None
        try:
            stub = self._get_backup_stub() if target_node == "backup" else self._get_primary_stub()
            response = stub.Download(bound_request, timeout=3.0)
            if target_node == "backup":
                logger.info("Serving request from backup")
        except grpc.RpcError as e:
            if e.code() == grpc.StatusCode.DATA_LOSS:
                logger.error(f"Integrity check failed at storage for '{request.filename}'")
                self.audit.log_event(
                    username=username,
                    action="DOWNLOAD",
                    resource=request.filename,
                    classification=file_classification,
                    result="ERROR",
                    reason="Integrity check failed: DATA_LOSS",
                )
                context.abort(grpc.StatusCode.DATA_LOSS, e.details())

            # Read failover if primary crashed between metadata and download
            if target_node == "primary" and e.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED) and self.backup_address:
                logger.warning("Primary failed during byte fetch, trying Backup failover...")
                try:
                    bak_stub = self._get_backup_stub()
                    response = bak_stub.Download(bound_request, timeout=3.0)
                    target_node = "backup"
                except grpc.RpcError as bak_err:
                    self.audit.log_event(
                        username=username,
                        action="DOWNLOAD",
                        resource=request.filename,
                        classification=file_classification,
                        result="ERROR",
                        reason=f"Backup download failed: {bak_err.details()}",
                    )
                    context.abort(bak_err.code(), bak_err.details())
            else:
                self.audit.log_event(
                    username=username,
                    action="DOWNLOAD",
                    resource=request.filename,
                    classification=file_classification,
                    result="ERROR",
                    reason=f"Download failed ({e.code().name}): {e.details()}",
                )
                context.abort(e.code(), e.details())

        # Audit ALLOW with actual classification from response
        actual_classification = response.metadata.classification if response.metadata.classification else file_classification
        self.audit.log_event(
            username=username,
            action="DOWNLOAD",
            resource=request.filename,
            classification=actual_classification,
            result="ALLOW",
        )
        logger.info(f"Download of '{request.filename}' successful by '{username}' (from {target_node.upper()})")
        return response

    def ListFiles(self, request, context):
        logger.info("ListFiles request received")

        # 1. JWT Authentication
        try:
            claims = extract_jwt_from_context(context, secret=self.jwt_secret)
        except ValueError as auth_err:
            self.audit.log_event(
                username="anonymous",
                action="LIST",
                resource="catalog",
                classification="UNKNOWN",
                result="DENY",
                reason=str(auth_err),
            )
            context.abort(grpc.StatusCode.UNAUTHENTICATED, str(auth_err))

        username = claims["sub"]
        role = claims["role"]
        clearance = claims["clearance"]

        # 2. RBAC Authorization
        allowed, reason = is_rbac_allowed(role, "LIST")
        if not allowed:
            self.audit.log_event(
                username=username,
                action="LIST",
                resource="catalog",
                classification=clearance,
                result="DENY",
                reason=reason,
            )
            context.abort(grpc.StatusCode.PERMISSION_DENIED, reason)

        # 3. Retrieve files from Storage (with failover support)
        response = None
        try:
            stub = self._get_primary_stub()
            response = stub.ListFiles(request, timeout=3.0)
        except grpc.RpcError as e:
            if e.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED) and self.backup_address:
                logger.warning("Primary unavailable, trying backup...")
                try:
                    bak_stub = self._get_backup_stub()
                    response = bak_stub.ListFiles(request, timeout=3.0)
                    logger.info("Serving list request from backup")
                except grpc.RpcError as bak_err:
                    self.audit.log_event(
                        username=username,
                        action="LIST",
                        resource="catalog",
                        classification=clearance,
                        result="ERROR",
                        reason=f"List failed on both nodes: {bak_err.details()}",
                    )
                    context.abort(bak_err.code(), bak_err.details())
            else:
                self.audit.log_event(
                    username=username,
                    action="LIST",
                    resource="catalog",
                    classification=clearance,
                    result="ERROR",
                    reason=f"List error ({e.code().name}): {e.details()}",
                )
                context.abort(e.code(), e.details())

        # 4. Filter files: Bell-LaPadula No Read Up (do not leak higher classified files)
        filtered_files = []
        for f in response.files:
            can_read, _ = is_bell_lapadula_allowed("READ", clearance, f.classification)
            if can_read:
                filtered_files.append(f)

        self.audit.log_event(
            username=username,
            action="LIST",
            resource="catalog",
            classification=clearance,
            result="ALLOW",
        )

        return storage_pb2.ListFilesResponse(files=filtered_files)

    def Delete(self, request, context):
        logger.info(f"Delete request received for '{request.filename}'")

        # 1. JWT Authentication
        try:
            claims = extract_jwt_from_context(context, secret=self.jwt_secret)
        except ValueError as auth_err:
            self.audit.log_event(
                username="anonymous",
                action="DELETE",
                resource=request.filename,
                classification="UNKNOWN",
                result="DENY",
                reason=str(auth_err),
            )
            context.abort(grpc.StatusCode.UNAUTHENTICATED, str(auth_err))

        username = claims["sub"]
        role = claims["role"]
        clearance = claims["clearance"]

        # 2. F13: Retrieve metadata via GetFileMetadata to check RBAC ownership
        # (Allows authorized owner/admin to delete corrupted files)
        try:
            stub = self._get_primary_stub()
            meta_res = stub.GetFileMetadata(storage_pb2.GetFileMetadataRequest(filename=request.filename), timeout=3.0)
            file_owner = meta_res.metadata.owner
            file_classification = meta_res.metadata.classification
            authorized_file_id = meta_res.metadata.file_id
        except grpc.RpcError as e:
            if e.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED):
                self.audit.log_event(
                    username=username,
                    action="DELETE",
                    resource=request.filename,
                    classification="UNKNOWN",
                    result="ERROR",
                    reason="Primary storage unavailable for write operation",
                )
                context.abort(grpc.StatusCode.UNAVAILABLE, "Primary storage is unavailable for delete operation.")
            else:
                self.audit.log_event(
                    username=username,
                    action="DELETE",
                    resource=request.filename,
                    classification="UNKNOWN",
                    result="ERROR",
                    reason=f"Delete metadata lookup failed: {e.details()}",
                )
                context.abort(e.code(), e.details())

        # 3. RBAC check (users can only delete own files, admins can delete all)
        allowed, reason = is_rbac_allowed(role, "DELETE", owner=file_owner, username=username)
        if not allowed:
            logger.warning(f"RBAC delete denial for user '{username}': {reason}")
            self.audit.log_event(
                username=username,
                action="DELETE",
                resource=request.filename,
                classification=file_classification,
                result="DENY",
                reason=reason,
            )
            context.abort(grpc.StatusCode.PERMISSION_DENIED, reason)

        # 4. Forward delete to Primary with bound file_id (F03: prevent race)
        bound_delete = storage_pb2.DeleteRequest(
            filename=request.filename,
            expected_file_id=authorized_file_id,
        )
        try:
            del_response = stub.Delete(bound_delete, timeout=3.0)
            self.audit.log_event(
                username=username,
                action="DELETE",
                resource=request.filename,
                classification=file_classification,
                result="ALLOW",
            )
            logger.info(f"Delete of '{request.filename}' successful by '{username}'")
            return del_response
        except grpc.RpcError as e:
            err_code = grpc.StatusCode.UNAVAILABLE if e.code() in (grpc.StatusCode.UNAVAILABLE, grpc.StatusCode.DEADLINE_EXCEEDED) else e.code()
            self.audit.log_event(
                username=username,
                action="DELETE",
                resource=request.filename,
                classification=file_classification,
                result="ERROR",
                reason=f"Delete execution failed: {e.details()}",
            )
            context.abort(err_code, e.details())


def serve():
    port = int(os.getenv("GATEWAY_PORT", "50051"))
    primary_address = os.getenv("PRIMARY_ADDRESS", "localhost:50052")
    backup_address = os.getenv("BACKUP_ADDRESS", "localhost:50053")
    jwt_secret = os.getenv("JWT_SECRET")
    if not jwt_secret or jwt_secret == "CHANGE_ME":
        err_msg = "JWT_SECRET environment variable is missing or unconfigured. Gateway aborting startup (FAIL CLOSED)."
        logger.critical(err_msg)
        raise RuntimeError(err_msg)

    project_root = Path(__file__).resolve().parent.parent
    certs_dir = Path(os.getenv("CERTS_DIR", project_root / "certs"))
    enable_mtls = os.getenv("ENABLE_MTLS", "true").lower() in ("true", "1", "yes")
    test_allow_insecure = os.getenv("TEST_ALLOW_INSECURE", "false").lower() in ("true", "1", "yes")

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    storage_pb2_grpc.add_SecureFileServiceServicer_to_server(
        GatewayServiceServicer(
            primary_address=primary_address,
            backup_address=backup_address,
            jwt_secret=jwt_secret,
        ),
        server,
    )

    bind_address = f"0.0.0.0:{port}"

    ca_path = certs_dir / "ca.crt"
    gw_crt_path = certs_dir / "gateway.crt"
    gw_key_path = certs_dir / "gateway.key"

    if enable_mtls:
        missing_files = []
        if not (ca_path.exists() and ca_path.is_file()):
            missing_files.append(str(ca_path))
        if not (gw_crt_path.exists() and gw_crt_path.is_file()):
            missing_files.append(str(gw_crt_path))
        if not (gw_key_path.exists() and gw_key_path.is_file()):
            missing_files.append(str(gw_key_path))

        if missing_files:
            err_msg = f"mTLS certificates missing or unreadable: {', '.join(missing_files)}. Gateway aborting startup (FAIL CLOSED)."
            logger.critical(err_msg)
            raise RuntimeError(err_msg)

        try:
            ca_bytes = ca_path.read_bytes()
            gw_crt_bytes = gw_crt_path.read_bytes()
            gw_key_bytes = gw_key_path.read_bytes()
            if not ca_bytes or not gw_crt_bytes or not gw_key_bytes:
                raise ValueError("One or more certificate files are empty.")

            server_credentials = grpc.ssl_server_credentials(
                private_key_certificate_chain_pairs=[(gw_key_bytes, gw_crt_bytes)],
                root_certificates=ca_bytes,
                require_client_auth=True,
            )
            port_assigned = server.add_secure_port(bind_address, server_credentials)
            if port_assigned == 0:
                raise RuntimeError(f"Failed to bind secure port to {bind_address}")
            logger.info(f"mTLS configured and bound to {bind_address} (require_client_auth=True)")
        except Exception as cert_err:
            err_msg = f"Failed to initialize mTLS credentials: {cert_err}. Gateway aborting startup (FAIL CLOSED)."
            logger.critical(err_msg)
            raise RuntimeError(err_msg)
    elif test_allow_insecure:
        logger.warning("WARNING: Explicit TEST_ALLOW_INSECURE=true is active. Opening insecure port bound to 127.0.0.1 for isolated tests only.")
        bind_address = f"127.0.0.1:{port}"
        server.add_insecure_port(bind_address)
    else:
        err_msg = "mTLS is disabled but TEST_ALLOW_INSECURE is not set. Gateway aborting startup (FAIL CLOSED)."
        logger.critical(err_msg)
        raise RuntimeError(err_msg)

    server.start()

    logger.info(f"==================================================")
    logger.info(f"API Gateway started on port: {port}")
    logger.info(f"mTLS Active:        {enable_mtls and ca_path.exists()}")
    logger.info(f"Routing to Primary: {primary_address}")
    logger.info(f"Routing to Backup:  {backup_address}")
    logger.info(f"==================================================")

    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        logger.info("Shutting down API Gateway...")
        server.stop(grace=1)


if __name__ == "__main__":
    serve()
