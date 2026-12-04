"""Dedicated FastMCP Server for HRMS Portal (Leaves, Regularizations, WFH, Attendance).

Run as: `python -m services.mcp.hrms_server`
"""

import logging
from services.mcp.auth import JWTHelper, get_current_auth_token
from services.mcp.instance import mcp
from services.mcp.tools import (  # noqa: F401
    attendance,
    events,
    leave,
    permissions,
    policies,
    regularization,
    summary,
    wfh,
    workplace,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("hrms-mcp-server")

if __name__ == "__main__":
    logger.info(" Starting Dedicated HRMS Portal MCP Server...")
    token = get_current_auth_token()
    if token:
        emp_id = JWTHelper.get_emp_id_from_token(token)
        logger.info(f" HRMS Auth Token verified for Employee ID: {emp_id}")
    mcp.run(transport="stdio")
