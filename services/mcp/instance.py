from mcp.server.fastmcp import FastMCP

from .api_client import HRMS_API_BASE_URL, HRMSAPIClient

# Shared FastMCP server and HRMS API client instances - imported by every
# module under mcp_server/tools/ so their @mcp.tool() decorators register
# against the same server, and server.py starts it once everything is
# registered.
mcp = FastMCP("hrms-management")
api_client = HRMSAPIClient(HRMS_API_BASE_URL)
