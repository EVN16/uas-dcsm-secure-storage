import os
import time
from typing import Dict, Optional, Tuple
import jwt
import grpc

DEMO_USERS: Dict[str, dict] = {
    "alice": {"role": "user", "clearance": "PUBLIC"},
    "evan": {"role": "user", "clearance": "CONFIDENTIAL"},
    "charlie": {"role": "user", "clearance": "SECRET"},
    "admin": {"role": "admin", "clearance": "SECRET"},
}


def get_jwt_secret() -> str:
    """Retrieve JWT secret from environment. Fail closed if missing or unconfigured."""
    secret = os.getenv("JWT_SECRET")
    if not secret or secret == "CHANGE_ME":
        raise RuntimeError(
            "JWT_SECRET environment variable is missing or unconfigured. "
            "A valid JWT secret is required for secure operation."
        )
    return secret


def create_token(
    sub: str,
    role: Optional[str] = None,
    clearance: Optional[str] = None,
    expires_in_seconds: int = 3600,
    secret: Optional[str] = None,
) -> str:
    """Generate a signed JWT token."""
    user_info = DEMO_USERS.get(sub.lower(), {})
    final_role = role or user_info.get("role", "user")
    final_clearance = clearance or user_info.get("clearance", "PUBLIC")

    now = int(time.time())
    payload = {
        "sub": sub.lower(),
        "role": final_role.lower(),
        "clearance": final_clearance.upper(),
        "iat": now,
        "exp": now + expires_in_seconds,
    }

    signing_key = secret or get_jwt_secret()
    token = jwt.encode(payload, signing_key, algorithm="HS256")
    return token


def validate_token(token: str, secret: Optional[str] = None) -> dict:
    """Validate JWT token signature and expiration, returning decoded payload."""
    if not token or not isinstance(token, str):
        raise ValueError("Token must be a non-empty string.")

    signing_key = secret or get_jwt_secret()

    try:
        payload = jwt.decode(
            token,
            signing_key,
            algorithms=["HS256"],
            options={"require": ["sub", "role", "clearance", "exp"]},
        )

        # F11: Validate claim types and domains to prevent unaudited errors
        sub = payload.get("sub")
        role = payload.get("role")
        clearance = payload.get("clearance")

        if not isinstance(sub, str) or not sub.strip():
            raise ValueError("JWT claim 'sub' must be a non-empty string.")
        if not isinstance(role, str):
            raise ValueError("JWT claim 'role' must be a string.")
        if not isinstance(clearance, str):
            raise ValueError("JWT claim 'clearance' must be a string.")

        valid_roles = ("user", "admin")
        if role.lower().strip() not in valid_roles:
            raise ValueError(f"JWT claim 'role' must be one of {valid_roles}, got '{role}'.")

        valid_clearances = ("PUBLIC", "CONFIDENTIAL", "SECRET")
        if clearance.upper().strip() not in valid_clearances:
            raise ValueError(f"JWT claim 'clearance' must be one of {valid_clearances}, got '{clearance}'.")

        return payload
    except jwt.ExpiredSignatureError:
        raise ValueError("JWT token has expired.")
    except jwt.InvalidSignatureError:
        raise ValueError("Invalid JWT signature.")
    except jwt.DecodeError as e:
        raise ValueError(f"Malformed JWT token: {e}")
    except Exception as e:
        raise ValueError(f"JWT validation error: {e}")


def extract_jwt_from_context(context: grpc.ServicerContext, secret: Optional[str] = None) -> dict:
    """Extract and validate Bearer JWT token from gRPC invocation metadata."""
    metadata = dict(context.invocation_metadata())

    # Metadata keys in gRPC are lowercase
    auth_header = metadata.get("authorization")
    if not auth_header:
        raise ValueError("Missing 'authorization' metadata in gRPC request.")

    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise ValueError("Authorization header must be formatted as 'Bearer <token>'.")

    token = parts[1].strip()
    return validate_token(token, secret=secret)
