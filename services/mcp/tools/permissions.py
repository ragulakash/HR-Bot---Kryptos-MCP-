from typing import Any, Dict, Optional

from services.mcp.auth import JWTHelper, get_current_auth_token
from services.mcp.instance import api_client, mcp


@mcp.tool()
async def get_role_permissions_pbac(
    role_id: Optional[int] = None,
    is_active: bool = True,
    page: int = 1,
    page_size: int = 10000,
) -> Dict[str, Any]:
    """
    Fetch PBAC permissions for a given role.

    Parameters:
    - role_id: Role ID (defaults to roleId from JWT token)
    - is_active: Filter for active permissions
    - page_size: Page size to return all permissions
    """
    current_token = get_current_auth_token()
    if role_id is None:
        role_id = JWTHelper.get_role_id_from_token(current_token) if current_token else None

    if not role_id:
        return {
            "success": False,
            "error": "Could not extract roleId from authentication token",
            "message": "Authentication error: Could not extract roleId from token",
        }

    result = await api_client.get_role_permissions_pbac(
        role_id,
        is_active=is_active,
        page=page,
        page_size=page_size,
    )
    if isinstance(result, dict) and "success" not in result:
        result["success"] = "error" not in result
    return result
