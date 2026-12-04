import logging
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


class PermissionsService:
    """Fetches and caches role permissions (PBAC) for the current auth token.

    Shared across the leave, WFH, and regularization flows - all three used to
    delegate to the same cached implementation on the old monolithic
    ChatService (`_get_wfh_permissions`), so this consolidates that into one
    place rather than duplicating the cache per domain.
    """

    def __init__(self, agent_service, session_store):
        self.agent = agent_service
        self.session = session_store
        self._permissions_cache_token: Optional[str] = None
        self._permissions_cache: set[str] = set()

    async def get_permissions(self, auth_token: str, conversation_id: Optional[str] = None) -> set[str]:
        if self._permissions_cache_token == auth_token and self._permissions_cache:
            if conversation_id:
                self.session.log_conversation_event(
                    conversation_id,
                    "tool_call",
                    {
                        "tool_name": "get_role_permissions_pbac",
                        "parameters": {"is_active": True},
                        "result": "cache_hit",
                    },
                )
            return self._permissions_cache

        try:
            tool_args = {"is_active": True}
            result = await self.agent.invoke_tool("get_role_permissions_pbac", tool_args)
            if conversation_id:
                self.session.log_conversation_event(
                    conversation_id,
                    "tool_call",
                    {
                        "tool_name": "get_role_permissions_pbac",
                        "parameters": tool_args,
                        "result": result,
                    },
                )
        except Exception as e:
            logger.error(f"Failed to fetch role permissions: {e}")
            if conversation_id:
                self.session.log_conversation_event(
                    conversation_id,
                    "tool_call",
                    {
                        "tool_name": "get_role_permissions_pbac",
                        "parameters": {"is_active": True},
                        "result": {"error": str(e)},
                    },
                )
            self._permissions_cache_token = auth_token
            self._permissions_cache = set()
            return self._permissions_cache

        items: List[Dict[str, Any]] = []
        if isinstance(result, dict):
            items = (
                result.get("items")
                or result.get("data")
                or result.get("permissions")
                or []
            )
        elif isinstance(result, list):
            items = result

        permissions = {
            item.get("permissionName")
            for item in items
            if isinstance(item, dict) and item.get("permissionName")
        }

        self._permissions_cache_token = auth_token
        self._permissions_cache = permissions
        return permissions
