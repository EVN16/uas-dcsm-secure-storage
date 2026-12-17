from typing import Optional, Tuple

SECURITY_LEVELS = {
    "PUBLIC": 1,
    "CONFIDENTIAL": 2,
    "SECRET": 3,
}


def is_rbac_allowed(
    role: str,
    action: str,
    owner: Optional[str] = None,
    username: Optional[str] = None,
) -> Tuple[bool, str]:
    """Check Role-Based Access Control (RBAC).

    Rules:
    - admin: Upload (yes), Download (yes), List (yes), Delete (all files)
    - user: Upload (yes), Download (yes), List (yes), Delete (only own files)
    """
    clean_role = role.lower().strip()
    clean_action = action.upper().strip()

    if clean_role == "admin":
        return True, ""

    if clean_role == "user":
        if clean_action in ("UPLOAD", "DOWNLOAD", "LIST"):
            return True, ""
        elif clean_action == "DELETE":
            if owner and username and owner.lower() == username.lower():
                return True, ""
            return False, f"RBAC: Users may only delete their own files (owner='{owner}', user='{username}')"
        else:
            return False, f"RBAC: Action '{clean_action}' is not permitted for role 'user'"

    return False, f"RBAC: Unknown role '{clean_role}'"


def is_bell_lapadula_allowed(
    action: str,
    subject_clearance: str,
    object_classification: str,
) -> Tuple[bool, str]:
    """Check Mandatory Access Control under Bell-LaPadula model.

    Clearance Levels:
    PUBLIC (1) < CONFIDENTIAL (2) < SECRET (3)

    Properties:
    1. Simple Security Property (No Read Up):
       Subject cannot read an object with a higher classification than subject's clearance.
    2. *-Property (No Write Down):
       Subject cannot write to an object with a lower classification than subject's clearance.
    """
    clean_action = action.upper().strip()
    s_level = SECURITY_LEVELS.get(subject_clearance.upper().strip(), 0)
    o_level = SECURITY_LEVELS.get(object_classification.upper().strip(), 0)

    if s_level == 0:
        return False, f"Bell-LaPadula: Invalid subject clearance '{subject_clearance}'"
    if o_level == 0:
        return False, f"Bell-LaPadula: Invalid object classification '{object_classification}'"

    # Read operations: No Read Up
    if clean_action in ("DOWNLOAD", "READ", "LIST"):
        if s_level < o_level:
            return False, "Bell-LaPadula: No Read Up"
        return True, ""

    # Write operations: No Write Down
    if clean_action in ("UPLOAD", "WRITE"):
        if s_level > o_level:
            return False, "Bell-LaPadula: No Write Down"
        return True, ""

    return True, ""
