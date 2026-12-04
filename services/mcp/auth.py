import logging
import os
from typing import Any, Dict, Optional

import jwt
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("hrms-mcp-server")


def get_current_auth_token() -> str:
    """Get the current auth token from environment - read fresh each time"""
    token = os.getenv("HRMS_AUTH_TOKEN", "")
    if not token:
        logger.warning("No auth token found in environment variable HRMS_AUTH_TOKEN")
    return token


class JWTHelper:
    """Helper class to decode JWT tokens"""

    @staticmethod
    def decode_token(token: str) -> Dict[str, Any]:
        """Decode JWT token without verification"""
        try:
            payload = jwt.decode(token, options={"verify_signature": False})
            logger.info(f"Decoded JWT payload keys: {list(payload.keys())}")
            if 'uid' in payload:
                logger.info(f"Found uid in token: {payload['uid']}")
            return payload
        except Exception as e:
            logger.error(f"Failed to decode JWT: {e}")
            return {}

    @staticmethod
    def get_emp_id_from_token(token: str) -> Optional[int]:
        """Extract empId from JWT token - looks for 'uid' field"""
        if not token:
            logger.error("No token provided to get_emp_id_from_token")
            return None

        logger.info(f"Extracting empId from token (length: {len(token)})")

        decoded = JWTHelper.decode_token(token)
        if decoded:
            # Check 'uid' field first as per your HRMS system
            for key in ['uid', 'empId', 'emp_id', 'employeeId', 'employee_id', 'sub', 'userId', 'user_id', 'id']:
                if key in decoded:
                    try:
                        emp_id = int(decoded[key])
                        logger.info(f" Successfully extracted empId={emp_id} from JWT field '{key}'")
                        return emp_id
                    except (ValueError, TypeError) as e:
                        logger.warning(f"Found key '{key}' but couldn't convert to int: {decoded[key]}")
                        continue
            logger.error(f" Could not find empId in token. Available keys: {list(decoded.keys())}")
        else:
            logger.error(" Token decoding returned empty dict")
        return None

    @staticmethod
    def get_role_id_from_token(token: str) -> Optional[int]:
        """Extract roleId from JWT token."""
        if not token:
            logger.error("No token provided to get_role_id_from_token")
            return None

        logger.info(f"Extracting roleId from token (length: {len(token)})")

        decoded = JWTHelper.decode_token(token)
        if decoded:
            for key in [
                "roleId",
                "roleid",
                "role_id",
                "roleID",
                "role",
                "roleTypeId",
                "roleTypeID",
            ]:
                if key in decoded:
                    try:
                        role_id = int(decoded[key])
                        logger.info(f" Successfully extracted roleId={role_id} from JWT field '{key}'")
                        return role_id
                    except (ValueError, TypeError):
                        logger.warning(f"Found key '{key}' but couldn't convert to int: {decoded[key]}")
                        continue
            logger.error(f" Could not find roleId in token. Available keys: {list(decoded.keys())}")
        else:
            logger.error(" Token decoding returned empty dict")
        return None

    @staticmethod
    def get_company_id_from_token(token: str) -> Optional[str]:
        """Extract companyId from JWT token."""
        decoded = JWTHelper.decode_token(token)
        for key in ["companyid", "companyId", "company_id"]:
            if key in decoded and decoded[key]:
                return str(decoded[key])
        return "b875bb95-e2c6-4415-bdd0-da6d8b659123"

    @staticmethod
    def get_branch_id_from_token(token: str) -> Optional[int]:
        """Extract branchId from JWT token."""
        decoded = JWTHelper.decode_token(token)
        for key in ["branchid", "branchId", "branch_id"]:
            if key in decoded and decoded[key]:
                try:
                    return int(decoded[key])
                except (ValueError, TypeError):
                    continue
        return 1
