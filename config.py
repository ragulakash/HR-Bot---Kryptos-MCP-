import logging
import os
from pathlib import Path
from typing import Any, Dict

from dotenv import load_dotenv

load_dotenv(override=True)

logger = logging.getLogger("hr-assistant-config")

# Project Directory Paths
BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"
FRONTEND_INDEX = FRONTEND_DIR / "index.html"
DOCUMENTS_DIR = BASE_DIR / "documents"
POLICIES_DIR = DOCUMENTS_DIR / "policies"


class Config:
    # Directory Paths
    BASE_DIR: Path = BASE_DIR
    FRONTEND_DIR: Path = FRONTEND_DIR
    FRONTEND_INDEX: Path = FRONTEND_INDEX
    DOCUMENTS_DIR: Path = DOCUMENTS_DIR
    POLICIES_DIR: Path = POLICIES_DIR

    # Google Gemini AI Configuration
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_GENERATION_MODEL: str = os.getenv("GEMINI_GENERATION_MODEL", "gemini-3.5-flash-lite")
    GEMINI_EMBEDDING_MODEL: str = os.getenv("GEMINI_EMBEDDING_MODEL", "text-embedding-004")

    # PostgreSQL Database with pgvector
    DATABASE_URL: str = os.getenv(
        "DATABASE_URL",
        "postgresql+psycopg://hr_admin:local_dev_password@localhost:5433/hr_assistant"
    )

    # Kryptos HRMS Portal Integration
    HRMS_API_BASE_URL: str = os.getenv("HRMS_API_BASE_URL", "https://portalapi.kryptosinfosys.com").rstrip("/")
    HRMS_AUTH_TOKEN: str = os.getenv("HRMS_AUTH_TOKEN", "")

    # Intervals Project & Time Tracking Integration (Read-Only)
    INTERVALS_API_BASE_URL: str = os.getenv("INTERVALS_API_BASE_URL", "https://api.myintervals.com").rstrip("/")
    INTERVALS_API_TOKEN: str = os.getenv("INTERVALS_API_TOKEN", "")

    # Azure OpenAI Service Configuration
    AZURE_OPENAI_API_KEY: str = os.getenv("AZURE_OPENAI_API_KEY", "")
    AZURE_OPENAI_ENDPOINT: str = os.getenv("AZURE_OPENAI_ENDPOINT", "").rstrip("/")
    AZURE_OPENAI_API_VERSION: str = os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview")
    AZURE_OPENAI_DEPLOYMENT: str = os.getenv("AZURE_OPENAI_DEPLOYMENT") or os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME", "gpt-4o")
    AZURE_OPENAI_DEPLOYMENT_NAME: str = AZURE_OPENAI_DEPLOYMENT

    # Active AI Provider: prefer Azure OpenAI if configured, otherwise Gemini
    AI_PROVIDER: str = "azure" if os.getenv("AZURE_OPENAI_API_KEY") else os.getenv("AI_PROVIDER", "gemini").lower()

    # Portal Permission Scope Mappings
    WFH_PERMISSION_NAMES = {
        "action_self": "wfh.action.self",
        "view_self": "wfh.view.self",
        "view_team": "wfh.view.team",
        "action_approver": "wfh.action.approver",
    }
    LEAVE_PERMISSION_NAMES = {
        "action_self": "leave.action.self",
        "view_self": "leave.view.self",
        "view_team": "leave.view.team",
        "action_approver": "leave.action.approver",
    }
    REGULARIZATION_PERMISSION_NAMES = {
        "view_own": "attendance.regularization.view.own",
        "apply": "attendance.regularization.apply",
        "view_team": "attendance.regularization.view.team",
        "action_approver": "attendance.regularization.action.approver",
    }

    @classmethod
    def get_status(cls) -> Dict[str, Any]:
        """Return system configuration telemetry status."""
        return {
            "ai_provider": cls.AI_PROVIDER,
            "azure_openai_configured": bool(cls.AZURE_OPENAI_API_KEY),
            "azure_openai_deployment": cls.AZURE_OPENAI_DEPLOYMENT if cls.AZURE_OPENAI_API_KEY else None,
            "gemini_api_key_present": bool(cls.GEMINI_API_KEY),
            "generation_model": cls.AZURE_OPENAI_DEPLOYMENT if cls.AI_PROVIDER == "azure" else cls.GEMINI_GENERATION_MODEL,
            "database_configured": bool(cls.DATABASE_URL),
            "hrms_token_present": bool(cls.HRMS_AUTH_TOKEN),
            "hrms_api_base_url": cls.HRMS_API_BASE_URL,
        }


config = Config()
