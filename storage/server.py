import os
import sys
import logging
from concurrent import futures
from typing import Optional
import grpc

from proto import storage_pb2, storage_pb2_grpc
from storage.storage_manager import StorageManager, IntegrityError, AlreadyExistsError, MetadataUnavailable
from storage.replication import ReplicationClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger("StorageServer")


def to_proto_metadata(meta: dict) -> storage_pb2.FileMetadata:
    """Convert metadata dictionary to protobuf FileMetadata."""
    return storage_pb2.FileMetadata(
        file_id=meta.get("file_id", ""),
        filename=meta.get("filename", ""),
        owner=meta.get("owner", ""),
        classification=meta.get("classification", ""),
        sha256=meta.get("sha256", ""),
        size=int(meta.get("size", 0)),
        created_at=meta.get("created_at", ""),
    )


class StorageServiceServicer(storage_pb2_grpc.SecureFileServiceServicer):
    """Storage node implementation serving file, replication, and integrity operations."""

    def __init__(
        self,
        node_role: str,
        data_dir: Optional[str] = None,
        backup_address: Optional[str] = None,
    ):
        self.node_role = node_role.lower()
        test_standalone = os.getenv("TEST_STANDALONE", "false").lower() in ("true", "1", "yes")

        # F11: Primary requires valid BACKUP_ADDRESS in final mode
        if self.node_role == "primary" and not backup_address and not test_standalone:
            raise RuntimeError(
                "Primary storage node requires BACKUP_ADDRESS for replication consistency. "
                "Specify BACKUP_ADDRESS or enable TEST_STANDALONE=true for isolated tests."
            )

        self.backup_address = backup_address if self.node_role == "primary" else None
        self.replication_client = (
            ReplicationClient(self.backup_address) if self.backup_address else None
        )
        self.manager = StorageManager(node_role=self.node_role, data_dir=data_dir)

    def Ping(self, request, context):
        logger.info(f"[{self.node_role.upper()}] Received Ping: '{request.message}'")
        return storage_pb2.PingResponse(
            success=True,
            message=f"PONG: {request.message}",
            node=self.node_role,
        )

    def Upload(self, request, context):
        if self.node_role == "backup":
            logger.warning("[BACKUP] Direct Upload rejected on Backup node. Write must go through Primary.")
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "Direct Upload rejected on Backup node.")

        logger.info(f"[{self.node_role.upper()}] Upload request for '{request.filename}' by '{request.owner}' [{request.classification}]")

        try:
            safe_filename = self.manager.validate_filename(request.filename)
        except ValueError as e:
            logger.warning(f"[{self.node_role.upper()}] Upload invalid argument: {e}")
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))

        file_lock = self.manager.get_file_lock(safe_filename)

        with file_lock:
            # 1. Stage upload locally (create-only check)
            try:
                op_id, meta = self.manager.stage_file(
                    filename=safe_filename,
                    content=request.content,
                    owner=request.owner,
                    classification=request.classification,
                )
                logger.info(f"[{self.node_role.upper()}] Staged '{safe_filename}' (op_id={op_id[:8]}). SHA-256: {meta['sha256'][:10]}...")
            except AlreadyExistsError as e:
                logger.warning(f"[{self.node_role.upper()}] Upload rejected (ALREADY_EXISTS): {e}")
                context.abort(grpc.StatusCode.ALREADY_EXISTS, str(e))
            except MetadataUnavailable as e:
                logger.error(f"[{self.node_role.upper()}] Metadata store error: {e}")
                context.abort(grpc.StatusCode.DATA_LOSS, f"Metadata store corrupted: {e}")
            except ValueError as e:
                logger.warning(f"[{self.node_role.upper()}] Upload invalid argument: {e}")
                context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
            except Exception as e:
                logger.error(f"[{self.node_role.upper()}] Local stage error: {e}")
                context.abort(grpc.StatusCode.INTERNAL, f"Storage staging error: {e}")

            # 2. Synchronous replication to Backup (only if Primary and backup configured)
            if self.node_role == "primary" and self.replication_client:
                replication_success = False
                error_msg = ""
                try:
                    replication_success = self.replication_client.replicate_file(
                        filename=safe_filename,
                        content=request.content,
                        metadata_dict=meta,
                    )
                    if not replication_success:
                        error_msg = "Backup node rejected replication."
                except Exception as rep_err:
                    error_msg = str(rep_err)

                if not replication_success:
                    logger.error(f"[{self.node_role.upper()}] Replication failed: {error_msg}. Rolling back staged upload...")
                    self.manager.rollback_staged_file(op_id)
                    context.abort(
                        grpc.StatusCode.UNAVAILABLE,
                        f"Replication to Backup failed ({error_msg}). Local upload was rolled back.",
                    )

            # 3. Commit staged upload locally after replication ACK
            try:
                committed_meta = self.manager.commit_staged_file(
                    filename=safe_filename,
                    op_id=op_id,
                    meta=meta,
                )
                logger.info(f"[{self.node_role.upper()}] Commit complete for '{safe_filename}'.")
            except AlreadyExistsError as e:
                self.manager.rollback_staged_file(op_id)
                logger.warning(f"[{self.node_role.upper()}] Commit collision: {e}")
                context.abort(grpc.StatusCode.ALREADY_EXISTS, str(e))
            except MetadataUnavailable as e:
                self.manager.rollback_staged_file(op_id)
                logger.error(f"[{self.node_role.upper()}] Metadata error during commit: {e}")
                context.abort(grpc.StatusCode.DATA_LOSS, f"Metadata store corrupted: {e}")
            except Exception as commit_err:
                self.manager.rollback_staged_file(op_id)
                logger.error(f"[{self.node_role.upper()}] Commit error: {commit_err}")
                context.abort(grpc.StatusCode.INTERNAL, f"Commit error: {commit_err}")

        upload_msg = (
            "File uploaded and replicated successfully"
            if (self.node_role == "primary" and self.replication_client)
            else "File uploaded locally"
        )
        return storage_pb2.UploadResponse(
            success=True,
            message=upload_msg,
            metadata=to_proto_metadata(committed_meta),
        )

    def Download(self, request, context):
        logger.info(f"[{self.node_role.upper()}] Download request for '{request.filename}'")
        try:
            content, meta = self.manager.get_file(request.filename, verify_integrity=True)

            # F02: Validate expected_file_id if provided (bound by Gateway authorization)
            if request.expected_file_id and meta.get("file_id") != request.expected_file_id:
                logger.warning(
                    f"[{self.node_role.upper()}] File identity mismatch for '{request.filename}': "
                    f"expected={request.expected_file_id}, actual={meta.get('file_id')}"
                )
                context.abort(
                    grpc.StatusCode.ABORTED,
                    "File has been modified since authorization. Re-authorize and retry.",
                )

            logger.info(f"[{self.node_role.upper()}] File '{request.filename}' passed integrity check ({len(content)} bytes)")
            return storage_pb2.DownloadResponse(
                success=True,
                message="File downloaded successfully",
                content=content,
                metadata=to_proto_metadata(meta),
            )
        except IntegrityError as e:
            logger.error(f"[{self.node_role.upper()}] INTEGRITY CHECK FAILED: {e}")
            context.abort(
                grpc.StatusCode.DATA_LOSS,
                "Integrity check failed: file has been tampered with or corrupted.",
            )
        except MetadataUnavailable as e:
            logger.error(f"[{self.node_role.upper()}] Metadata store error: {e}")
            context.abort(grpc.StatusCode.DATA_LOSS, f"Metadata store corrupted: {e}")
        except ValueError as e:
            logger.warning(f"[{self.node_role.upper()}] Download invalid argument: {e}")
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))
        except FileNotFoundError as e:
            logger.warning(f"[{self.node_role.upper()}] File not found: {e}")
            context.abort(grpc.StatusCode.NOT_FOUND, str(e))
        except Exception as e:
            logger.error(f"[{self.node_role.upper()}] Download error: {e}")
            context.abort(grpc.StatusCode.INTERNAL, f"Storage internal error: {e}")

    def ListFiles(self, request, context):
        logger.info(f"[{self.node_role.upper()}] ListFiles request")
        try:
            files_meta = self.manager.list_files()
            proto_files = [to_proto_metadata(m) for m in files_meta]
            return storage_pb2.ListFilesResponse(files=proto_files)
        except MetadataUnavailable as e:
            logger.error(f"[{self.node_role.upper()}] Metadata store error: {e}")
            context.abort(grpc.StatusCode.DATA_LOSS, f"Metadata store corrupted: {e}")
        except Exception as e:
            logger.error(f"[{self.node_role.upper()}] ListFiles error: {e}")
            context.abort(grpc.StatusCode.INTERNAL, f"Storage internal error: {e}")

    def Delete(self, request, context):
        if self.node_role == "backup":
            logger.warning("[BACKUP] Direct Delete rejected on Backup node. Delete must go through Primary.")
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "Direct Delete rejected on Backup node.")

        logger.info(f"[{self.node_role.upper()}] Delete request for '{request.filename}'")
        try:
            safe_filename = self.manager.validate_filename(request.filename)
        except ValueError as e:
            logger.warning(f"[{self.node_role.upper()}] Delete invalid argument: {e}")
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))

        file_lock = self.manager.get_file_lock(safe_filename)

        with file_lock:
            # 1. Verify existence before coordinating deletion
            meta = self.manager.get_metadata(safe_filename)
            if not meta:
                logger.warning(f"[{self.node_role.upper()}] File '{safe_filename}' not found for deletion.")
                context.abort(grpc.StatusCode.NOT_FOUND, f"File '{safe_filename}' not found.")

            # F03: Validate expected_file_id to prevent race with delete/recreate
            if request.expected_file_id and meta.get("file_id") != request.expected_file_id:
                logger.warning(
                    f"[{self.node_role.upper()}] Delete identity mismatch for '{safe_filename}': "
                    f"expected={request.expected_file_id}, actual={meta.get('file_id')}"
                )
                context.abort(
                    grpc.StatusCode.ABORTED,
                    "File has been modified since authorization check. Re-authorize and retry.",
                )

            # 2. Replicate deletion to Backup FIRST if Primary
            if self.node_role == "primary" and self.replication_client:
                backup_deleted = False
                try:
                    backup_deleted = self.replication_client.replicate_delete(safe_filename)
                except Exception as e:
                    logger.error(f"[{self.node_role.upper()}] ReplicateDelete exception: {e}")
                    backup_deleted = False

                if not backup_deleted:
                    logger.error(f"[{self.node_role.upper()}] Backup failed to delete replica. Aborting Primary delete to prevent desync.")
                    context.abort(
                        grpc.StatusCode.UNAVAILABLE,
                        "Backup node failed to delete replica or is unavailable. Deletion aborted to maintain consistency.",
                    )

            # 3. Only delete on Primary once Backup deletion succeeds
            try:
                self.manager.delete_file(safe_filename)
                logger.info(f"[{self.node_role.upper()}] File '{safe_filename}' deleted locally.")
            except MetadataUnavailable as e:
                logger.error(f"[{self.node_role.upper()}] Metadata store error: {e}")
                context.abort(grpc.StatusCode.DATA_LOSS, f"Metadata store corrupted: {e}")
            except Exception as e:
                logger.error(f"[{self.node_role.upper()}] Delete error: {e}")
                context.abort(grpc.StatusCode.INTERNAL, f"Storage internal error: {e}")

        return storage_pb2.DeleteResponse(
            success=True,
            message=f"File '{safe_filename}' deleted successfully",
        )

    def GetFileMetadata(self, request, context):
        """Retrieve file metadata without reading physical file bytes from disk (F08, F13)."""
        logger.info(f"[{self.node_role.upper()}] GetFileMetadata request for '{request.filename}'")
        try:
            safe_filename = self.manager.validate_filename(request.filename)
            meta = self.manager.get_metadata(safe_filename)
        except MetadataUnavailable as e:
            logger.error(f"[{self.node_role.upper()}] Metadata error: {e}")
            context.abort(grpc.StatusCode.DATA_LOSS, f"Metadata store corrupted: {e}")
        except ValueError as e:
            logger.warning(f"[{self.node_role.upper()}] GetFileMetadata invalid argument: {e}")
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(e))

        if not meta:
            logger.warning(f"[{self.node_role.upper()}] File '{safe_filename}' not found for metadata.")
            context.abort(grpc.StatusCode.NOT_FOUND, f"File '{safe_filename}' not found.")

        return storage_pb2.GetFileMetadataResponse(
            success=True,
            message="Metadata retrieved successfully",
            metadata=to_proto_metadata(meta),
        )

    # Internal replication RPCs
    def ReplicateFile(self, request, context):
        if self.node_role != "backup":
            logger.warning(f"[{self.node_role.upper()}] ReplicateFile rejected: node is not Backup.")
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "Replication RPCs are only accepted by Backup nodes.")

        logger.info(f"[{self.node_role.upper()}] Received ReplicateFile for '{request.filename}'")

        # F15: Verify actual size and SHA-256 against metadata before committing replica!
        actual_size = len(request.content)
        if actual_size != request.metadata.size:
            err_msg = f"Replication size mismatch: expected {request.metadata.size}, got {actual_size}"
            logger.error(f"[BACKUP] {err_msg}")
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, err_msg)

        actual_sha256 = self.manager.compute_sha256(request.content)
        if actual_sha256.lower() != request.metadata.sha256.lower():
            err_msg = f"Replication SHA-256 mismatch: expected {request.metadata.sha256}, got {actual_sha256}"
            logger.error(f"[BACKUP] {err_msg}")
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, err_msg)

        if not request.metadata.file_id or not request.metadata.owner or not request.metadata.classification:
            err_msg = "Replication metadata missing required identity/classification attributes."
            logger.error(f"[BACKUP] {err_msg}")
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, err_msg)

        # F09: Validate schema consistency
        if not request.metadata.owner.strip():
            err_msg = "Replication metadata 'owner' must be non-blank."
            logger.error(f"[BACKUP] {err_msg}")
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, err_msg)

        valid_classifications = ("PUBLIC", "CONFIDENTIAL", "SECRET")
        if request.metadata.classification.upper() not in valid_classifications:
            err_msg = f"Replication metadata 'classification' must be one of {valid_classifications}, got '{request.metadata.classification}'."
            logger.error(f"[BACKUP] {err_msg}")
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, err_msg)

        if request.metadata.filename and request.metadata.filename != request.filename:
            err_msg = f"Replication filename mismatch: request='{request.filename}', metadata='{request.metadata.filename}'."
            logger.error(f"[BACKUP] {err_msg}")
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, err_msg)

        if not request.metadata.created_at:
            err_msg = "Replication metadata 'created_at' must not be empty."
            logger.error(f"[BACKUP] {err_msg}")
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, err_msg)

        try:
            meta = self.manager.save_file(
                filename=request.filename,
                content=request.content,
                owner=request.metadata.owner,
                classification=request.metadata.classification,
                file_id=request.metadata.file_id,
                created_at=request.metadata.created_at,
                allow_overwrite=True,
            )
            logger.info(f"[{self.node_role.upper()}] Replica verified and saved for '{request.filename}' (SHA-256: {actual_sha256[:10]}...)")
            return storage_pb2.ReplicateFileResponse(
                success=True,
                message="Replica verified and saved successfully",
            )
        except MetadataUnavailable as e:
            logger.error(f"[{self.node_role.upper()}] Metadata error during replica save: {e}")
            context.abort(grpc.StatusCode.DATA_LOSS, f"Metadata store corrupted: {e}")
        except Exception as e:
            logger.error(f"[{self.node_role.upper()}] ReplicateFile error: {e}")
            context.abort(grpc.StatusCode.INTERNAL, f"Failed to save replica: {e}")

    def ReplicateDelete(self, request, context):
        if self.node_role != "backup":
            logger.warning(f"[{self.node_role.upper()}] ReplicateDelete rejected: node is not Backup.")
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "Replication RPCs are only accepted by Backup nodes.")

        logger.info(f"[{self.node_role.upper()}] Received ReplicateDelete for '{request.filename}'")
        try:
            self.manager.delete_file(request.filename)
            return storage_pb2.ReplicateDeleteResponse(
                success=True,
                message="Replica delete processed",
            )
        except FileNotFoundError:
            # Idempotent: already deleted
            return storage_pb2.ReplicateDeleteResponse(
                success=True,
                message="Replica already deleted",
            )
        except MetadataUnavailable as e:
            logger.error(f"[{self.node_role.upper()}] Metadata error during replica delete: {e}")
            context.abort(grpc.StatusCode.DATA_LOSS, f"Metadata store corrupted: {e}")
        except Exception as e:
            logger.error(f"[{self.node_role.upper()}] ReplicateDelete error: {e}")
            context.abort(grpc.StatusCode.INTERNAL, f"Failed to delete replica on Backup: {e}")


def serve():
    node_role = os.getenv("NODE_ROLE", "primary").lower()

    # F10: Reject invalid node roles at startup
    valid_roles = ("primary", "backup")
    if node_role not in valid_roles:
        err_msg = f"Invalid NODE_ROLE='{node_role}'. Must be one of: {valid_roles}. Aborting startup."
        logger.critical(err_msg)
        raise RuntimeError(err_msg)

    port = int(os.getenv("STORAGE_PORT", "50052"))
    bind_host = os.getenv("STORAGE_BIND_HOST", "127.0.0.1")
    backup_address = os.getenv("BACKUP_ADDRESS")
    data_dir = os.getenv("DATA_DIR")

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    storage_pb2_grpc.add_SecureFileServiceServicer_to_server(
        StorageServiceServicer(
            node_role=node_role,
            data_dir=data_dir,
            backup_address=backup_address,
        ),
        server,
    )

    bind_address = f"{bind_host}:{port}"
    server.add_insecure_port(bind_address)
    server.start()

    logger.info(f"==================================================")
    logger.info(f"Storage Server started as [{node_role.upper()}]")
    logger.info(f"Listening on port: {port} ({bind_address})")
    if backup_address and node_role == "primary":
        logger.info(f"Replicating to Backup at: {backup_address}")
    logger.info(f"==================================================")

    try:
        server.wait_for_termination()
    except KeyboardInterrupt:
        logger.info(f"Shutting down [{node_role.upper()}] storage server...")
        server.stop(grace=1)


if __name__ == "__main__":
    serve()
