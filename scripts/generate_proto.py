#!/usr/bin/env python3
"""Script to compile proto/storage.proto into Python gRPC code."""

import os
import sys
from pathlib import Path
from grpc_tools import protoc

def generate_proto():
    project_root = Path(__file__).resolve().parent.parent
    proto_dir = project_root / "proto"
    proto_file = proto_dir / "storage.proto"

    if not proto_file.exists():
        print(f"Error: {proto_file} does not exist.")
        sys.exit(1)

    print(f"Compiling {proto_file}...")

    command = [
        "grpc_tools.protoc",
        f"-I{proto_dir}",
        f"--python_out={proto_dir}",
        f"--grpc_python_out={proto_dir}",
        str(proto_file),
    ]

    res = protoc.main(command)
    if res != 0:
        print(f"Failed to generate proto code, exit code: {res}")
        sys.exit(res)

    grpc_file = proto_dir / "storage_pb2_grpc.py"
    if grpc_file.exists():
        content = grpc_file.read_text(encoding="utf-8")
        # Ensure import compatibility both as direct import and package import
        fixed = content.replace(
            "import storage_pb2 as storage__pb2",
            "try:\n    from proto import storage_pb2 as storage__pb2\nexcept ImportError:\n    import storage_pb2 as storage__pb2"
        )
        grpc_file.write_text(fixed, encoding="utf-8")

    print("Proto code successfully generated in proto/ directory.")

if __name__ == "__main__":
    generate_proto()
