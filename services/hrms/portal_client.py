import json
import logging
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import httpx

from config import Config
from utils.auth_helper import JWTHelper, get_default_auth_token

logger = logging.getLogger("hrms-portal-client")


class HRMSPortalClient:
    """Strictly LIVE HTTP client for HRMS Portal APIs (portalapi.kryptosinfosys.com).
    Directly retrieves all real-time data from the company's portal."""

    def __init__(self, base_url: str = Config.HRMS_API_BASE_URL, default_token: Optional[str] = None):
        self.base_url = base_url.rstrip("/")
        self.default_token = default_token or get_default_auth_token()

    def _get_headers(self, auth_token: Optional[str] = None) -> Dict[str, str]:
        token = auth_token or self.default_token or get_default_auth_token()
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def _resolve_emp_id(self, auth_token: Optional[str] = None, emp_id: Optional[int] = None) -> Optional[int]:
        if emp_id is not None:
            return emp_id
        token = auth_token or self.default_token or get_default_auth_token()
        return JWTHelper.get_emp_id_from_token(token)

    def _resolve_role_id(self, auth_token: Optional[str] = None, role_id: Optional[int] = None) -> Optional[int]:
        if role_id is not None:
            return role_id
        token = auth_token or self.default_token or get_default_auth_token()
        return JWTHelper.get_role_id_from_token(token)

    async def get_leave_entitlements(
        self,
        year: Optional[int] = None,
        emp_id: Optional[int] = None,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Directly retrieve live annual leave entitlements and balances from the portal."""
        resolved_emp_id = self._resolve_emp_id(auth_token, emp_id)
        if not resolved_emp_id:
            return {
                "success": False,
                "error": "Employee ID could not be extracted from the authentication token. Please provide a valid HRMS token."
            }

        target_year = year or datetime.now().year
        url = f"{self.base_url}/api/LeaveEntitlements/filter"
        params = {"empId": resolved_emp_id, "year": target_year}

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, params=params, headers=self._get_headers(auth_token))
                if resp.status_code == 401:
                    return {
                        "success": False,
                        "error": "HTTP 401 Unauthorized: The HRMS session token is expired or invalid. Please refresh HRMS_AUTH_TOKEN with a live token from the portal."
                    }
                resp.raise_for_status()
                data = resp.json()
                return {"success": True, "year": target_year, "emp_id": resolved_emp_id, "entitlements": data}
        except httpx.HTTPStatusError as e:
            return {"success": False, "error": f"HRMS Portal API returned HTTP {e.response.status_code}: {e.response.text}"}
        except Exception as e:
            logger.error(f"Error fetching live leave entitlements: {e}")
            return {"success": False, "error": f"Failed to connect to HRMS portal at {self.base_url}: {str(e)}"}

    async def get_leave_history(
        self,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
        status: Optional[int] = None,
        emp_id: Optional[int] = None,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Directly retrieve live leave application history from the portal."""
        resolved_emp_id = self._resolve_emp_id(auth_token, emp_id)
        if not resolved_emp_id:
            return {"success": False, "error": "Employee ID could not be extracted from token."}

        if not from_date or not to_date:
            today = datetime.now()
            from_date = from_date or today.replace(day=1).strftime("%Y-%m-%d")
            next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
            to_date = to_date or (next_month - timedelta(days=1)).strftime("%Y-%m-%d")

        payload = {
            "empId": resolved_emp_id,
            "reportingManagerId": None,
            "status": status,
            "pageNumber": 1,
            "pageSize": 20,
            "fromDate": from_date,
            "toDate": to_date
        }

        url = f"{self.base_url}/api/Leave/history"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, json=payload, headers=self._get_headers(auth_token))
                if resp.status_code == 401:
                    return {"success": False, "error": "HTTP 401 Unauthorized: Token expired or invalid."}
                resp.raise_for_status()
                data = resp.json()
                return {"success": True, "data": data, "from_date": from_date, "to_date": to_date}
        except Exception as e:
            logger.error(f"Error fetching live leave history: {e}")
            return {"success": False, "error": str(e)}

    async def get_leave_types(self, auth_token: Optional[str] = None) -> Dict[str, Any]:
        """Directly retrieve live leave types from the portal."""
        url = f"{self.base_url}/api/LeaveTypes"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, headers=self._get_headers(auth_token))
                resp.raise_for_status()
                return {"success": True, "leave_types": resp.json()}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def get_wfh_history(
        self,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
        emp_id: Optional[int] = None,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Directly retrieve live WFH history from the portal."""
        resolved_emp_id = self._resolve_emp_id(auth_token, emp_id)
        if not resolved_emp_id:
            return {"success": False, "error": "Employee ID could not be extracted from token."}

        if not from_date or not to_date:
            today = datetime.now()
            from_date = from_date or today.replace(day=1).strftime("%Y-%m-%d")
            next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
            to_date = to_date or (next_month - timedelta(days=1)).strftime("%Y-%m-%d")

        payload = {
            "empId": resolved_emp_id,
            "pageNumber": 1,
            "pageSize": 20,
            "fromDate": from_date,
            "toDate": to_date,
        }
        url = f"{self.base_url}/api/WFH/history"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, json=payload, headers=self._get_headers(auth_token))
                if resp.status_code == 401:
                    return {"success": False, "error": "HTTP 401 Unauthorized: Token expired."}
                resp.raise_for_status()
                return {"success": True, "data": resp.json(), "from_date": from_date, "to_date": to_date}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def get_todays_leave_records(
        self,
        scope: str = "ORGANIZATION",
        manager_id: Optional[int] = None,
        target_date: Optional[str] = None,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Retrieve today's active leave records dynamically from the portal (/api/Leave/history).
        - For HR (ORGANIZATION): payload is {"pageNumber": 1, "pageSize": 50}
        - For Reporting Manager (TEAM): payload is {"reportingManagerId": int(manager_id), "pageNumber": 1, "pageSize": 50}
        Omit empId and null fields so the portal backend does not filter them out.
        """
        date_str = target_date or datetime.now().strftime("%Y-%m-%d")
        payload: Dict[str, Any] = {
            "pageNumber": 1,
            "pageSize": 50
        }
        if scope == "TEAM" and manager_id is not None:
            try:
                payload["reportingManagerId"] = int(manager_id)
            except (ValueError, TypeError):
                payload["reportingManagerId"] = manager_id

        if date_str:
            payload["fromDate"] = date_str
            payload["toDate"] = date_str

        url = f"{self.base_url}/api/Leave/history"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, json=payload, headers=self._get_headers(auth_token))
                if resp.status_code == 401:
                    return {"success": False, "error": "HTTP 401 Unauthorized: Token expired or invalid."}
                resp.raise_for_status()
                data = resp.json()
                return {"success": True, "data": data, "target_date": date_str, "scope": scope}
        except Exception as e:
            logger.error(f"Error fetching today's leave records: {e}")
            return {"success": False, "error": str(e), "target_date": date_str, "scope": scope}

    async def get_todays_wfh_records(
        self,
        scope: str = "ORGANIZATION",
        manager_id: Optional[int] = None,
        target_date: Optional[str] = None,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Retrieve today's active WFH records directly from the portal via /api/reports/special-wfh.
        Uses parameterless request (just hit execute with Bearer token) as specified by the portal.
        Falls back to /api/WFH/history if the report endpoint is unavailable.
        """
        date_str = target_date or datetime.now().strftime("%Y-%m-%d")
        headers = self._get_headers(auth_token)
        url_report = f"{self.base_url}/api/reports/special-wfh"

        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                # 1. Try /api/reports/special-wfh (parameterless execute)
                resp = await client.get(url_report, headers=headers)
                if resp.status_code == 405:  # Method Not Allowed for GET -> try POST
                    resp = await client.post(url_report, json={}, headers=headers)

                if resp.status_code == 401:
                    return {"success": False, "error": "HTTP 401 Unauthorized: Token expired or invalid."}

                if resp.status_code == 200:
                    return {"success": True, "data": resp.json(), "target_date": date_str, "scope": scope, "endpoint": "/api/reports/special-wfh"}

                # If report endpoint returned 404/500, fallback to /api/WFH/history
                logger.warning(f"Report endpoint returned {resp.status_code}, falling back to /api/WFH/history")
                url_fallback = f"{self.base_url}/api/WFH/history"
                payload: Dict[str, Any] = {
                    "pageNumber": 1,
                    "pageSize": 50,
                    "query": ""
                }
                if scope == "TEAM" and manager_id is not None:
                    try:
                        payload["reportingManagerId"] = int(manager_id)
                    except (ValueError, TypeError):
                        payload["reportingManagerId"] = manager_id
                if date_str:
                    payload["fromDate"] = date_str
                    payload["toDate"] = date_str

                fb_resp = await client.post(url_fallback, json=payload, headers=headers)
                if fb_resp.status_code == 401:
                    return {"success": False, "error": "HTTP 401 Unauthorized: Token expired or invalid."}
                fb_resp.raise_for_status()
                return {"success": True, "data": fb_resp.json(), "target_date": date_str, "scope": scope, "endpoint": "/api/WFH/history"}

        except Exception as e:
            logger.error(f"Error fetching today's WFH records: {e}")
            return {"success": False, "error": str(e), "target_date": date_str, "scope": scope}

    async def get_pending_attendances(
        self,
        year: Optional[int] = None,
        month: Optional[int] = None,
        emp_id: Optional[int] = None,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Directly retrieve live pending attendance regularization records from the portal."""
        resolved_emp_id = self._resolve_emp_id(auth_token, emp_id)
        if not resolved_emp_id:
            return {"success": False, "error": "Employee ID could not be extracted from token."}

        params = {
            "Page": 1,
            "PageSize": 20,
            "Month": month,
            "Year": year,
            "UserId": resolved_emp_id,
            "Status": "Pending",
        }
        params = {k: v for k, v in params.items() if v is not None}
        url = f"{self.base_url}/api/attendance/regularizations/my/pending-attendances"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, params=params, headers=self._get_headers(auth_token))
                if resp.status_code == 401:
                    return {"success": False, "error": "HTTP 401 Unauthorized: Token expired."}
                resp.raise_for_status()
                return {"success": True, "records": resp.json()}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def get_regularizations(
        self,
        status: Optional[str] = "Pending",
        year: Optional[int] = None,
        month: Optional[int] = None,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Directly retrieve live attendance regularizations from the portal."""
        params = {
            "Page": 1,
            "PageSize": 20,
            "Month": month,
            "Year": year,
            "Status": status,
        }
        params = {k: v for k, v in params.items() if v is not None}
        url = f"{self.base_url}/api/attendance/regularizations"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, params=params, headers=self._get_headers(auth_token))
                resp.raise_for_status()
                return {"success": True, "regularizations": resp.json()}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def calculate_leave_days(
        self,
        leave_type_id: int,
        from_date: str,
        to_date: str,
        from_day_part: int = 1,
        to_day_part: int = 1,
        emp_id: Optional[int] = None,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Directly calculate effective days and Loss Of Pay via the live portal."""
        resolved_emp_id = self._resolve_emp_id(auth_token, emp_id)
        if not resolved_emp_id:
            return {"success": False, "error": "Employee ID could not be extracted from token."}

        payload = {
            "empId": resolved_emp_id,
            "leaveTypeId": leave_type_id,
            "fromDate": from_date,
            "toDate": to_date,
            "fromLeaveDayPart": from_day_part,
            "toLeaveDayPart": to_day_part,
        }
        url = f"{self.base_url}/api/Leave/calculate-leave-days"
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(url, json=payload, headers=self._get_headers(auth_token))
                resp.raise_for_status()
                return {"success": True, "calculation": resp.json()}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def get_role_permissions(
        self,
        role_id: Optional[int] = None,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Directly fetch role permissions from the live portal."""
        resolved_role_id = self._resolve_role_id(auth_token, role_id)
        if not resolved_role_id:
            return {"success": False, "error": "Role ID could not be extracted from token."}

        url = f"{self.base_url}/api/auth/permissions-v2/permissions"
        params = {"roleId": resolved_role_id, "isActive": True, "page": 1, "pageSize": 100}
        try:
            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.get(url, params=params, headers=self._get_headers(auth_token))
                resp.raise_for_status()
                return {"success": True, "role_id": resolved_role_id, "permissions": resp.json()}
        except Exception as e:
            return {"success": False, "error": str(e)}


portal_client = HRMSPortalClient()

