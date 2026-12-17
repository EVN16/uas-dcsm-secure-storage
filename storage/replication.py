import logging
from typing import Optional
import grpc

from proto import storage_pb2, storage_pb2_grpc

logger = logging.getLogger("ReplicationClient")


class ReplicationClient:
    """Client used by Primary storage to replicate operations to Backup node synchronously."""

    def __init__(self, backup_address: Optional[str]):
        self.backup_address = backup_address

    def replicate_file(self, filename: str, content: bytes, metadata_dict: dict, timeout: float = 3.0) -> bool:
        """Send file bytes and metadata to Backup node synchronously."""
        if not self.backup_address:
            logger.info("No BACKUP_ADDRESS configured, skipping replication.")
            return True

        proto_meta = storage_pb2.FileMetadata(
            file_id=metadata_dict.get("file_id", ""),
            filename=metadata_dict.get("filename", ""),
            owner=metadata_dict.get("owner", ""),
            classification=metadata_dict.get("classification", ""),
            sha256=metadata_dict.get("sha256", ""),
            size=int(metadata_dict.get("size", 0)),
            created_at=metadata_dict.get("created_at", ""),
        )

        req = storage_pb2.ReplicateFileRequest(
            filename=filename,
            content=content,
            metadata=proto_meta,
        )

        try:
            logger.info(f"Sending synchronous replica of '{filename}' to Backup ({self.backup_address})...")
            with grpc.insecure_channel(self.backup_address) as channel:
                stub = storage_pb2_grpc.SecureFileServiceStub(channel)
                res = stub.ReplicateFile(req, timeout=timeout)
                if res.success:
                    logger.info(f"Backup ({self.backup_address}) acknowledged replication of '{filename}'.")
                    return True
                else:
                    logger.error(f"Backup ({self.backup_address}) rejected replication of '{filename}': {res.message}")
                    return False
        except grpc.RpcError as e:
            logger.error(f"Replication RPC error to Backup ({self.backup_address}): {e.code().name} - {e.details()}")
            raise

    def replicate_delete(self, filename: str, timeout: float = 3.0) -> bool:
        """Notify Backup node to delete a replica."""
        if not self.backup_address:
            return True

        req = storage_pb2.ReplicateDeleteRequest(filename=filename)
        try:
            with grpc.insecure_channel(self.backup_address) as channel:
                stub = storage_pb2_grpc.SecureFileServiceStub(channel)
                res = stub.ReplicateDelete(req, timeout=timeout)
                logger.info(f"Backup acknowledged deletion of replica '{filename}': {res.success}")
                return bool(res.success)
        except grpc.RpcError as e:
            logger.error(f"ReplicateDelete to Backup failed: {e.code().name} - {e.details()}")
            return False
        except Exception as e:
            logger.error(f"ReplicateDelete unexpected exception: {e}")
            return False

