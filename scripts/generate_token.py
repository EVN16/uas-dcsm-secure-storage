#!/usr/bin/env python3
"""CLI utility to generate demo JWT tokens."""

import argparse
import sys
import os
from pathlib import Path

# Ensure project root is on sys.path for direct script execution
project_root = Path(__file__).resolve().parent.parent
if str(project_root) not in sys.path:
    sys.path.insert(0, str(project_root))

from gateway.auth import create_token, DEMO_USERS



def main():
    parser = argparse.ArgumentParser(description="Generate demo JWT for testing")
    parser.add_argument("user", choices=list(DEMO_USERS.keys()) + ["custom"], help="User profile")
    parser.add_argument("--role", default=None, help="Custom role (user/admin)")
    parser.add_argument("--clearance", default=None, help="Custom clearance (PUBLIC/CONFIDENTIAL/SECRET)")
    parser.add_argument("--exp", type=int, default=3600, help="Expiration in seconds")
    parser.add_argument("--secret", default=None, help="JWT signing secret override")

    args = parser.parse_args()

    token = create_token(
        sub=args.user,
        role=args.role,
        clearance=args.clearance,
        expires_in_seconds=args.exp,
        secret=args.secret,
    )

    print(token)


if __name__ == "__main__":
    main()
