import os
import json
import uuid
import hashlib
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple


class IntegrityError(Exception):
    """Raised when file content SHA-256 does not match recorded metadata checksum."""
    pass


class AlreadyExistsError(Exception):
    """Raised when an operation attempts to overwrite an existing committed file (create-only)."""
    pass


class MetadataUnavailable(Exception):
    """Raised when metadata.json exists but is corrupt, unparseable, or has invalid schema."""
    pass


class StorageManager:
    """Manages physical file operations, SHA-256 checksums, and JSON metadata."""

    def __init__(self, node_role: str, data_dir: Optional[str] = None):
        self.node_role = node_role.lower()
        if data_dir:
            self.base_dir = Path(data_dir).resolve()
        else:
            project_root = Path(__file__).resolve().parent.parent
            self.base_dir = (project_root / "data" / self.node_role).resolve()

        self.files_dir = (self.base_dir / "files").resolve()
        self.staging_dir = (self.base_dir / ".staging").resolve()
        self.metadata_file = (self.base_dir / "metadata.json").resolve()
        self._lock = threading.Lock()
        self._file_locks: Dict[str, threading.Lock] = {}
        self._locks_mutex = threading.Lock()

        # Ensure directories exist
        self.files_dir.mkdir(parents=True, exist_ok=True)
        self.staging_dir.mkdir(parents=True, exist_ok=True)

        # F08: Distinguish fresh empty store from existing store with missing catalog
        if not self.metadata_file.exists():
            # Check if files directory already has data files (orphaned state)
            existing_files = list(self.files_dir.glob("*")) if self.files_dir.exists() else []
            data_files = [f for f in existing_files if f.name not in (".gitkeep",)]
            if data_files:
                raise MetadataUnavailable(
                    f"metadata.json is missing but {len(data_files)} data file(s) exist in {self.files_dir}. "
                    "This indicates a corrupted state. Recovery is required before operation."
                )
            self._save_metadata_dict({})

    def validate_filename(self, filename: str) -> str:
        """Validate filename and prevent path traversal."""
        if not filename or not isinstance(filename, str):
            raise ValueError("Filename must be a non-empty string.")

        cleaned = filename.strip()
        if not cleaned:
            raise ValueError("Filename cannot be empty or whitespace.")

        # F04: Normalize to lowercase canonical form to prevent Windows
        # case-insensitive filesystem alias issues (e.g. Report.txt vs report.txt)
        cleaned = cleaned.lower()

        # Reject path separators and traversal attempts
        if "/" in cleaned or "\\" in cleaned or ".." in cleaned or ":" in cleaned:
            raise ValueError(f"Path traversal or illegal characters detected in filename: '{filename}'")

        path_name = Path(cleaned).name
        if path_name != cleaned:
            raise ValueError(f"Invalid filename structure: '{filename}'")

        if cleaned in ("metadata.json", ".gitkeep", "files"):
            raise ValueError(f"Filename '{cleaned}' is reserved.")

        # Verify resolved path is strictly within files_dir
        target_path = (self.files_dir / cleaned).resolve()
        try:
            target_path.relative_to(self.files_dir)
        except ValueError:
            raise ValueError(f"Path traversal detected: '{filename}' resolves outside target directory.")

        return cleaned

    def _load_metadata_dict(self) -> Dict[str, dict]:
        """Load all metadata from JSON file. Fail closed if corrupted or invalid."""
        if not self.metadata_file.exists():
            return {}

        try:
            with open(self.metadata_file, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if not content:
                    raise MetadataUnavailable("metadata.json is empty or truncated.")
                data = json.loads(content)
        except (json.JSONDecodeError, OSError) as e:
            raise MetadataUnavailable(f"metadata.json is corrupted or unreadable: {e}")

        if not isinstance(data, dict):
            raise MetadataUnavailable("metadata.json root schema must be a dictionary.")

        for key, entry in data.items():
            if not isinstance(entry, dict) or "filename" not in entry or "sha256" not in entry:
                raise MetadataUnavailable(f"Corrupted metadata entry detected for '{key}'.")

        return data

    def _save_metadata_dict(self, data: Dict[str, dict]) -> None:
        """Atomically save metadata dictionary to JSON file with flush and sync."""
        temp_file = self.metadata_file.with_suffix(f".tmp.{uuid.uuid4().hex}")
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        temp_file.replace(self.metadata_file)

    @staticmethod
    def compute_sha256(content: bytes) -> str:
        """Compute SHA-256 hex digest for byte content."""
        return hashlib.sha256(content).hexdigest()

    def get_file_lock(self, filename: str) -> threading.Lock:
        """Retrieve or create a per-filename lock to serialize concurrent operations."""
        safe_filename = self.validate_filename(filename)
        with self._locks_mutex:
            if safe_filename not in self._file_locks:
                self._file_locks[safe_filename] = threading.Lock()
            return self._file_locks[safe_filename]

    def stage_file(
        self,
        filename: str,
        content: bytes,
        owner: str,
        classification: str,
        file_id: Optional[str] = None,
        created_at: Optional[str] = None,
        allow_overwrite: bool = False,
    ) -> Tuple[str, dict]:
        """Stage file bytes in .staging directory. Validates create-only constraint."""
        safe_filename = self.validate_filename(filename)

        with self._lock:
            metadata = self._load_metadata_dict()
            target_file = self.files_dir / safe_filename
            if not allow_overwrite and (safe_filename in metadata or target_file.exists()):
                raise AlreadyExistsError(f"File '{safe_filename}' already exists (Upload is create-only).")

        sha256_hash = self.compute_sha256(content)
        size = len(content)
        file_id = file_id or str(uuid.uuid4())
        created_at = created_at or datetime.now(timezone.utc).isoformat()

        op_id = uuid.uuid4().hex
        staged_path = self.staging_dir / f"{op_id}.tmp"

        with open(staged_path, "wb") as f:
            f.write(content)

        meta = {
            "file_id": file_id,
            "filename": safe_filename,
            "owner": owner,
            "classification": classification.upper(),
            "sha256": sha256_hash,
            "size": size,
            "created_at": created_at,
        }
        return op_id, meta

    def commit_staged_file(self, filename: str, op_id: str, meta: dict, allow_overwrite: bool = False) -> dict:
        """Atomically commit staged file into files directory and update metadata."""
        safe_filename = self.validate_filename(filename)
        staged_path = self.staging_dir / f"{op_id}.tmp"
        if not staged_path.exists():
            raise FileNotFoundError(f"Staged transaction artifact '{op_id}' not found.")

        target_file = self.files_dir / safe_filename

        with self._lock:
            metadata = self._load_metadata_dict()
            if not allow_overwrite and (safe_filename in metadata or target_file.exists()):
                try:
                    staged_path.unlink()
                except OSError:
                    pass
                raise AlreadyExistsError(f"File '{safe_filename}' already exists (Upload is create-only).")

            # Atomically replace target with staged file
            staged_path.replace(target_file)
            metadata[safe_filename] = meta
            self._save_metadata_dict(metadata)

        return meta

    def rollback_staged_file(self, op_id: str) -> None:
        """Safely discard staged transaction artifact on failure without touching committed files."""
        staged_path = self.staging_dir / f"{op_id}.tmp"
        if staged_path.exists():
            try:
                staged_path.unlink()
            except OSError:
                pass

    def save_file(
        self,
        filename: str,
        content: bytes,
        owner: str,
        classification: str,
        file_id: Optional[str] = None,
        created_at: Optional[str] = None,
        allow_overwrite: bool = False,
    ) -> dict:
        """Save file bytes and write metadata using staging and atomic commit."""
        safe_filename = self.validate_filename(filename)
        lock = self.get_file_lock(safe_filename)
        with lock:
            op_id, meta = self.stage_file(
                filename=safe_filename,
                content=content,
                owner=owner,
                classification=classification,
                file_id=file_id,
                created_at=created_at,
                allow_overwrite=allow_overwrite,
            )
            return self.commit_staged_file(
                filename=safe_filename,
                op_id=op_id,
                meta=meta,
                allow_overwrite=allow_overwrite,
            )

    def get_file(self, filename: str, verify_integrity: bool = True) -> Tuple[bytes, dict]:
        """Retrieve file bytes and metadata, with SHA-256 integrity verification."""
        safe_filename = self.validate_filename(filename)

        with self._lock:
            metadata = self._load_metadata_dict()
            meta = metadata.get(safe_filename)

        target_file = self.files_dir / safe_filename
        if not meta or not target_file.exists():
            raise FileNotFoundError(f"File '{safe_filename}' not found.")

        with open(target_file, "rb") as f:
            content = f.read()

        if verify_integrity:
            actual_sha256 = self.compute_sha256(content)
            expected_sha256 = meta.get("sha256", "")
            if actual_sha256.lower() != expected_sha256.lower():
                raise IntegrityError(
                    f"Integrity check failed for '{safe_filename}': "
                    f"expected SHA-256 '{expected_sha256}', actual computed '{actual_sha256}'"
                )

        return content, meta

    def get_metadata(self, filename: str) -> Optional[dict]:
        """Retrieve metadata for a specific file."""
        safe_filename = self.validate_filename(filename)
        with self._lock:
            metadata = self._load_metadata_dict()
            return metadata.get(safe_filename)

    def list_files(self) -> List[dict]:
        """List all files metadata."""
        with self._lock:
            metadata = self._load_metadata_dict()
            return list(metadata.values())

    def delete_file(self, filename: str) -> bool:
        """Delete physical file and its metadata."""
        safe_filename = self.validate_filename(filename)

        with self._lock:
            metadata = self._load_metadata_dict()
            if safe_filename not in metadata:
                target_file = self.files_dir / safe_filename
                if target_file.exists():
                    try:
                        target_file.unlink()
                    except OSError:
                        pass
                raise FileNotFoundError(f"File '{safe_filename}' not found.")

            # Remove from metadata
            del metadata[safe_filename]
            self._save_metadata_dict(metadata)

        target_file = self.files_dir / safe_filename
        if target_file.exists():
            target_file.unlink()

        return True
