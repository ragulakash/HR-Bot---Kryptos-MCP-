import base64
import json
import logging
import os
from typing import Any, Dict, Optional

from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

logger = logging.getLogger("auth-helper")

# Swagger UI OpenAPI HTTP Bearer Security Scheme
http_bearer_security = HTTPBearer(
    auto_error=False,
    description="Paste your JWT here (no need to type 'Bearer ')."
)


def get_default_auth_token() -> str:
    """Retrieve the fallback HRMS auth token from environment."""
    return os.getenv("HRMS_AUTH_TOKEN", "").strip().strip('"').strip("'")


def extract_auth_token(
    credentials: Optional[Any] = None,
    authorization: Optional[str] = None
) -> Optional[str]:
    """Dynamically extracts token from either HTTPBearer credentials, Header string, or plain token."""
    # If the first argument passed was actually a raw string (e.g. from Header(None))
    if isinstance(credentials, str):
        clean = credentials.strip().strip('"').strip("'")
        if clean.startswith("Bearer "):
            return clean.split("Bearer ", 1)[1].strip()
        return clean

    if credentials and hasattr(credentials, "credentials") and credentials.credentials:
        return credentials.credentials.strip()

    if authorization:
        clean = authorization.strip().strip('"').strip("'")
        if clean.startswith("Bearer "):
            return clean.split("Bearer ", 1)[1].strip()
        return clean
    return None


class JWTHelper:
    """Decodes JWT tokens without requiring server secret key to read claims."""

    @staticmethod
    def decode_token(token: Optional[str]) -> Optional[Dict[str, Any]]:
        if not token:
            return None

        clean_token = token.strip().strip('"').strip("'")
        if clean_token.startswith("Bearer "):
            clean_token = clean_token.split("Bearer ", 1)[1].strip()

        parts = clean_token.split(".")
        if len(parts) != 3:
            logger.warning("Malformed JWT token string.")
            return None

        try:
            payload = parts[1]
            payload += "=" * (-len(payload) % 4)
            decoded_bytes = base64.urlsafe_b64decode(payload)
            return json.loads(decoded_bytes.decode("utf-8"))
        except Exception as e:
            logger.error(f"Failed to decode JWT payload: {e}")
            return None

    @classmethod
    def get_emp_id_from_token(cls, token: Optional[str]) -> Optional[int]:
        claims = cls.decode_token(token)
        if not claims:
            return None

        for key in ["uid", "empId", "employeeId", "nameid", "sub"]:
            val = claims.get(key)
            if val is not None:
                try:
                    return int(val)
                except (ValueError, TypeError):
                    continue
        return None

    @classmethod
    def get_role_id_from_token(cls, token: Optional[str]) -> Optional[int]:
        claims = cls.decode_token(token)
        if not claims:
            return None

        for key in ["roleid", "roleId", "RoleId"]:
            val = claims.get(key)
            if val is not None:
                try:
                    return int(val)
                except (ValueError, TypeError):
                    continue
        return None

    @classmethod
    def get_employee_code_from_token(cls, token: Optional[str]) -> Optional[str]:
        claims = cls.decode_token(token)
        if not claims:
            return None
        return claims.get("empcode") or claims.get("employeeCode")

    @classmethod
    def get_user_name_from_token(cls, token: Optional[str]) -> Optional[str]:
        claims = cls.decode_token(token)
        if not claims:
            return None
        return claims.get("uname") or claims.get("name") or claims.get("unique_name")

    @classmethod
    def get_role_name_from_token(cls, token: Optional[str]) -> Optional[str]:
        claims = cls.decode_token(token)
        if not claims:
            return None
        return (
            claims.get("rolename")
            or claims.get("roleName")
            or claims.get("http://schemas.microsoft.com/ws/2008/06/identity/claims/role")
            or claims.get("role")
        )

    @classmethod
    def resolve_caller_scope(cls, token: Optional[str]) -> Dict[str, Any]:
        """
        Dynamically resolves caller scope without hardcoding role IDs or static names:
        - Scope 'ORGANIZATION': Role contains HR / Human Resource / People / Admin keywords
        - Scope 'TEAM': Role contains Manager / Lead / Director / Supervisor, or user has reportees
        - Scope 'UNAUTHORIZED': Non-manager and non-HR (e.g. Individual contributor / Trainee)
        """
        claims = cls.decode_token(token)
        if not claims:
            return {
                "scope": "UNAUTHORIZED",
                "role_name": "Unknown",
                "emp_id": None,
                "is_hr": False,
                "is_manager": False,
                "user_name": None,
                "emp_code": None,
            }

        emp_id = cls.get_emp_id_from_token(token)
        role_name = (cls.get_role_name_from_token(token) or "").strip()
        role_lower = role_name.lower()

        # Dynamic semantic capability matching - no hardcoded IDs!
        hr_keywords = ("hr", "human resource", "people operations", "admin")
        manager_keywords = ("manager", "lead", "director", "supervisor", "head")

        is_hr = any(kw in role_lower for kw in hr_keywords)
        is_manager = any(kw in role_lower for kw in manager_keywords)

        if is_hr:
            scope = "ORGANIZATION"
        elif is_manager:
            scope = "TEAM"
        else:
            scope = "UNAUTHORIZED"

        return {
            "scope": scope,
            "role_name": role_name,
            "emp_id": emp_id,
            "is_hr": is_hr,
            "is_manager": is_manager,
            "user_name": cls.get_user_name_from_token(token),
            "emp_code": cls.get_employee_code_from_token(token),
        }


