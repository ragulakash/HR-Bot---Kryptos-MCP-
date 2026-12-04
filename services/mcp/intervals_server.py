"""Dedicated FastMCP Server for MyIntervals (Strictly Read-Only).

Run as: `python -m services.mcp.intervals_server`
Exposes projects, tasks, milestones, clients, team members, and timesheets.
SECURITY GUARANTEE: Zero mutation endpoints (HTTP GET only).
"""

import logging
from mcp.server.fastmcp import FastMCP
from services.intervals.client import intervals_client
from services.mcp.tools import intervals as intervals_tools

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("intervals-mcp-server")

# Dedicated FastMCP instance for Intervals
intervals_mcp = FastMCP("intervals-management")

# Register all strictly read-only Intervals tools
intervals_mcp.add_tool(intervals_tools.get_intervals_profile)
intervals_mcp.add_tool(intervals_tools.get_intervals_projects)
intervals_mcp.add_tool(intervals_tools.get_intervals_project_details)
intervals_mcp.add_tool(intervals_tools.get_intervals_project_updates)
intervals_mcp.add_tool(intervals_tools.get_intervals_tasks)
intervals_mcp.add_tool(intervals_tools.get_intervals_task_details)
intervals_mcp.add_tool(intervals_tools.get_intervals_task_notes)
intervals_mcp.add_tool(intervals_tools.get_intervals_time_entries)
intervals_mcp.add_tool(intervals_tools.get_intervals_daily_summary)
intervals_mcp.add_tool(intervals_tools.get_intervals_milestones)
intervals_mcp.add_tool(intervals_tools.get_intervals_clients)
intervals_mcp.add_tool(intervals_tools.get_intervals_people)

if __name__ == "__main__":
    logger.info(" Starting Dedicated MyIntervals Read-Only MCP Server...")
    intervals_mcp.run(transport="stdio")
