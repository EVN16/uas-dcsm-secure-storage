import os


class ClientConfig:
    """Client configuration loaded from environment or defaults."""
    STORAGE_PORT = int(os.getenv("STORAGE_PORT", "50052"))
    GATEWAY_PORT = int(os.getenv("GATEWAY_PORT", "50051"))
    TEST_PRIMARY_PORT = int(os.getenv("TEST_PRIMARY_PORT", "59070"))
    TEST_BACKUP_PORT = int(os.getenv("TEST_BACKUP_PORT", "59071"))
    TEST_GATEWAY_PORT = int(os.getenv("TEST_GATEWAY_PORT", "59072"))
    DEFAULT_STORAGE_ADDRESS = os.getenv("STORAGE_ADDRESS", f"localhost:{STORAGE_PORT}")
    DEFAULT_GATEWAY_ADDRESS = os.getenv("GATEWAY_ADDRESS", f"localhost:{GATEWAY_PORT}")
