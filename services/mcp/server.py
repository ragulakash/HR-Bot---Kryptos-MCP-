"""Entrypoint for the HRMS MCP tool server.

Run as `python -m services.mcp.server` (not as a bare script path) so the
package's absolute imports resolve.
"""

import logging

from services.mcp.auth import JWTHelper, get_current_auth_token
from services.mcp.instance import mcp

# Import tool modules for their @mcp.tool() registration side effects.
from services.mcp.tools import (  # noqa: F401
    attendance,
    events,
    intervals,
    leave,
    permissions,
    policies,
    regularization,
    summary,
    wfh,
    workplace,
)

logger = logging.getLogger("hrms-mcp-server")

if __name__ == "__main__":
    logger.info(" Starting HRMS MCP Server...")
    current_token = get_current_auth_token()
    if current_token:
        logger.info(f" Auth token present at startup (length: {len(current_token)})")
        # Try to decode to verify
        emp_id = JWTHelper.get_emp_id_from_token(current_token)
        if emp_id:
            logger.info(f" Token is valid. Employee ID: {emp_id}")
        else:
            logger.warning(" Could not extract employee ID from token")
    else:
        logger.warning(" No auth token at startup - will be read fresh on each request")
    mcp.run(transport="stdio")
