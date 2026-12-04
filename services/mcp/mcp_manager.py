import logging
import os
import subprocess
import sys
import time

logger = logging.getLogger(__name__)

# Launched as `python -m mcp_server.server` (rather than a bare file path) so
# the package's absolute imports (`from mcp_server.auth import ...` etc.)
# resolve - running the .py file directly would not put the project root on
# sys.path.
MCP_SERVER_MODULE = "mcp_server.server"


class MCPServerManager:
    """Manages MCP server for HRMS"""

    def __init__(self):
        self.mcp_process = None
        self.is_running = False
        self.current_auth_token = None

    def start_mcp_server(self, auth_token: str = ""):
        """Start MCP server as a subprocess with auth token"""
        if self.is_running and self.current_auth_token == auth_token:
            logger.info("MCP server already running with same token")
            return True

        # If server is running with different token, restart it
        if self.is_running and self.current_auth_token != auth_token:
            logger.info("Restarting MCP server with new token")
            self.cleanup()

        try:
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            mcp_server_entry_file = os.path.join(project_root, "mcp_server", "server.py")

            if not os.path.exists(mcp_server_entry_file):
                logger.error(f"MCP server file not found at: {mcp_server_entry_file}")
                return False

            # Set up environment with auth token
            env = os.environ.copy()
            env['HRMS_AUTH_TOKEN'] = auth_token

            forward_logs = os.getenv("MCP_FORWARD_LOGS", "false").strip().lower() in {
                "1",
                "true",
                "yes",
                "on",
            }
            if forward_logs:
                logger.info("MCP server logs will be forwarded to the main console (MCP_FORWARD_LOGS=true).")

            logger.info(f"Starting MCP server subprocess...")

            # Start the MCP server as a module so its absolute package imports resolve
            self.mcp_process = subprocess.Popen(
                [sys.executable, "-m", MCP_SERVER_MODULE],
                stdin=subprocess.PIPE,
                stdout=None if forward_logs else subprocess.PIPE,
                stderr=None if forward_logs else subprocess.PIPE,
                cwd=project_root,
                env=env
            )

            # Give it time to start
            time.sleep(2)

            # Check if process is still running
            if self.mcp_process.poll() is None:
                self.is_running = True
                self.current_auth_token = auth_token
                logger.info(f" MCP server started successfully with PID: {self.mcp_process.pid}")
                return True
            else:
                stderr_output = self.mcp_process.stderr.read() if self.mcp_process.stderr else b""
                logger.error(f" MCP server process terminated immediately")
                logger.error(f"stderr: {stderr_output.decode()}")
                return False

        except Exception as e:
            logger.error(f" Failed to start MCP server: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False

    def cleanup(self):
        """Clean up MCP server process"""
        if self.mcp_process and self.is_running:
            try:
                self.mcp_process.terminate()
                self.mcp_process.wait(timeout=5)
                logger.info("MCP server terminated")
            except:
                try:
                    self.mcp_process.kill()
                    logger.info("MCP server killed")
                except:
                    pass
            finally:
                self.is_running = False
                self.current_auth_token = None
