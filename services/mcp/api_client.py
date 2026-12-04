import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional

import httpx

from .auth import JWTHelper, get_current_auth_token

logger = logging.getLogger("hrms-mcp-server")

HRMS_API_BASE_URL = "https://portalapi.kryptosinfosys.com"


class HRMSAPIClient:
    """Client to interact with the HRMS APIs"""

    def __init__(self, base_url: str):
        self.base_url = base_url
        self.client = httpx.AsyncClient(timeout=30.0)
        logger.info(f"HRMSAPIClient initialized with base URL: {base_url}")

    def _get_headers(self, auth_token: str = None) -> Dict[str, str]:
        """Get headers with fresh auth token"""
        if not auth_token:
            auth_token = get_current_auth_token()

        headers = {"Content-Type": "application/json"}
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"
            logger.info(f"Using auth token (first 20 chars): {auth_token[:20]}...")
        else:
            logger.warning(" No auth token available for headers")
        return headers

    async def get_role_permissions_pbac(
        self,
        role_id: int,
        is_active: bool = True,
        page: int = 1,
        page_size: int = 10000,
    ):
        """Fetch PBAC permissions for a given role."""
        try:
            params = {
                "roleId": role_id,
                "isActive": is_active,
                "page": page,
                "pageSize": page_size,
            }
            response = await self.client.get(
                f"{self.base_url}/api/auth/permissions-v2/permissions",
                params=params,
                headers=self._get_headers()
            )
            response.raise_for_status()
            result = response.json()
            items = result.get("items") if isinstance(result, dict) else None
            count = len(items) if isinstance(items, list) else "N/A"
            logger.info(
                "Fetched permissions for roleId=%s, isActive=%s, count=%s",
                role_id,
                is_active,
                count,
            )
            return result
        except Exception as e:
            logger.error(f"Error fetching role permissions: {e}")
            return {"error": str(e)}

    async def get_leave_history(self, payload: Dict[str, Any]):
        """Get leave history using POST request with payload"""
        try:
            logger.info(f" Fetching leave history with payload: {json.dumps(payload, indent=2)}")
            response = await self.client.post(
                f"{self.base_url}/api/Leave/history",
                json=payload,
                headers=self._get_headers()
            )

            logger.info(f"Leave history API response status: {response.status_code}")

            if response.status_code == 401:
                logger.error(" 401 Unauthorized - Auth token invalid")
                return {"error": "Unauthorized", "status_code": 401}

            response.raise_for_status()
            result = response.json()
            logger.info(f" Leave history fetched successfully. Records: {len(result.get('data', []))}")
            return result
        except httpx.HTTPStatusError as e:
            logger.error(f" HTTP error fetching leave history: {e.response.status_code}")
            logger.error(f"Response body: {e.response.text}")
            return {"error": f"HTTP {e.response.status_code}", "details": e.response.text}
        except Exception as e:
            logger.error(f" Error fetching leave history: {e}")
            return {"error": str(e)}

    async def get_leave_statuses(self):
        """Get all possible leave statuses"""
        try:
            response = await self.client.get(
                f"{self.base_url}/api/Leave/statuses",
                headers=self._get_headers()
            )
            logger.info(f"Leave statuses response status: {response.status_code}")

            if response.status_code == 401:
                logger.error("401 Unauthorized")
                return {"error": "Unauthorized", "status_code": 401}

            response.raise_for_status()
            result = response.json()
            logger.info(f" Leave statuses fetched successfully")
            return result
        except Exception as e:
            logger.error(f"Error fetching leave statuses: {e}")
            return {"error": str(e)}

    async def get_leave_types(self):
        """Get all leave types from API"""
        try:
            logger.info(" Fetching leave types from API...")
            response = await self.client.get(
                f"{self.base_url}/api/LeaveTypes",
                headers=self._get_headers()
            )
            logger.info(f"Leave types response status: {response.status_code}")

            if response.status_code == 401:
                logger.error(" 401 Unauthorized")
                return {"error": "Unauthorized", "status_code": 401}

            response.raise_for_status()
            result = response.json()
            logger.info(f" Leave types fetched successfully: {len(result) if isinstance(result, list) else 'N/A'} types")
            return {"leave_types": result, "success": True}
        except Exception as e:
            logger.error(f" Error fetching leave types: {e}")
            return {"error": str(e)}

    async def get_leave_day_parts(self):
        """Get all possible leave day parts"""
        try:
            response = await self.client.get(
                f"{self.base_url}/api/Leave/leavedaypart",
                headers=self._get_headers()
            )
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f"Error fetching leave day parts: {e}")
            return {"error": str(e)}

    async def get_leave_entitlements(self, emp_id: int, year: int):
        """Get leave entitlements (allocations) for an employee and year."""
        try:
            logger.info(f" Fetching leave entitlements for empId={emp_id}, year={year}")
            response = await self.client.get(
                f"{self.base_url}/api/LeaveEntitlements/filter",
                params={"empId": emp_id, "year": year},
                headers=self._get_headers()
            )
            logger.info(f"Leave entitlements response status: {response.status_code}")

            if response.status_code == 401:
                logger.error(" 401 Unauthorized when fetching leave entitlements")
                return {"error": "Unauthorized", "status_code": 401}

            response.raise_for_status()
            data = response.json()
            logger.info(
                " Leave entitlements fetched successfully. Records: %s",
                len(data) if isinstance(data, list) else "N/A",
            )
            return {"entitlements": data, "success": True}
        except Exception as e:
            logger.error(f" Error fetching leave entitlements: {e}")
            return {"error": str(e)}

    async def calculate_leave_days(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Calculate leave days and exceeding days for a given range."""
        try:
            logger.info(f" Calculating leave days with payload: {json.dumps(payload, indent=2)}")
            response = await self.client.post(
                f"{self.base_url}/api/Leave/calculate-leave-days",
                json=payload,
                headers=self._get_headers()
            )
            logger.info(f"Leave calculation response status: {response.status_code}")
            response.raise_for_status()
            data = response.json()
            logger.info(" Leave calculation successful")
            return data
        except Exception as e:
            logger.error(f" Error calculating leave days: {e}")
            return {"error": str(e)}

    async def get_leave_policies(self) -> Dict[str, Any]:
        """Get all leave policies."""
        try:
            logger.info(" Fetching leave policies from API...")
            response = await self.client.get(
                f"{self.base_url}/api/LeavePolicies",
                headers=self._get_headers()
            )
            logger.info(f"Leave policies response status: {response.status_code}")
            response.raise_for_status()
            data = response.json()
            logger.info(
                " Leave policies fetched successfully. Records: %s",
                len(data) if isinstance(data, list) else "N/A",
            )
            return {"policies": data, "success": True}
        except Exception as e:
            logger.error(f" Error fetching leave policies: {e}")
            return {"error": str(e)}

    async def apply_leave(self, leave_data: Dict[str, Any]):
        """Apply for leave with proper payload structure"""
        try:
            current_token = get_current_auth_token()

            logger.info("="*80)
            logger.info(" API CLIENT: Applying leave")
            logger.info(f"URL: {self.base_url}/api/Leave/apply")
            logger.info(f"Payload: {json.dumps(leave_data, indent=2)}")
            logger.info(f"Auth token present: {bool(current_token)}")
            logger.info("="*80)

            response = await self.client.post(
                f"{self.base_url}/api/Leave/apply",
                json=leave_data,
                headers=self._get_headers(current_token)
            )

            logger.info(f"API Response Status: {response.status_code}")
            logger.info(f"API Response Body: {response.text}")

            if response.status_code == 401:
                logger.error(" 401 Unauthorized - Token invalid")
                return {
                    "success": False,
                    "error": "Unauthorized",
                    "message": "Authentication token is invalid or expired"
                }

            response.raise_for_status()
            result = response.json()

            logger.info(f" Leave application successful for empId={leave_data['empId']}!")

            return {"success": True, "data": result, "message": "Leave application submitted successfully"}

        except httpx.HTTPStatusError as e:
            logger.error("="*80)
            logger.error(f" HTTP error applying leave")
            logger.error(f"Status Code: {e.response.status_code}")
            logger.error(f"Response Body: {e.response.text}")
            logger.error("="*80)
            # Try to extract a human-friendly message from the response body
            friendly_message = f"Failed to apply leave. Status: {e.response.status_code}"
            try:
                body = e.response.json()
                if isinstance(body, dict) and body.get("message"):
                    friendly_message = body.get("message")
            except Exception:
                # fall back to default friendly_message
                pass
            return {
                "success": False,
                "error": f"HTTP {e.response.status_code}",
                "details": e.response.text,
                "message": friendly_message
            }
        except Exception as e:
            logger.error("="*80)
            logger.error(f" Exception applying leave: {type(e).__name__}")
            logger.error(f"Error details: {str(e)}")
            logger.error("="*80)
            return {
                "success": False,
                "error": str(e),
                "message": f"Failed to apply leave: {str(e)}"
            }

    async def bulk_leave_action(self, leave_transaction_ids: List[int], status: int):
        """Bulk approve/reject leave requests."""
        try:
            payload = {
                "leaveTransactionIds": leave_transaction_ids,
                "status": status,
            }
            response = await self.client.post(
                f"{self.base_url}/api/Leave/bulk-action",
                json=payload,
                headers=self._get_headers()
            )
            response.raise_for_status()
            result = response.json()
            return {"success": True, "data": result}
        except httpx.HTTPStatusError as e:
            logger.error(f" HTTP error processing bulk leave action: {e.response.status_code}")
            logger.error(f"Response body: {e.response.text}")
            return {"error": f"HTTP {e.response.status_code}", "details": e.response.text}
        except Exception as e:
            logger.error(f" Error processing bulk leave action: {e}")
            return {"error": str(e)}

    async def get_regularizations(self, params: dict, auth_token: Optional[str] = None):
        try:
            resp = await self.client.get(
                f"{self.base_url}/api/attendance/regularizations",
                params=params,
                headers=self._get_headers(auth_token)
            )
            if resp.status_code == 401:
                logger.error("401 Unauthorized fetching regularizations - session token expired")
                return {"success": False, "error": "HTTP 401 Unauthorized: Session token expired.", "items": [], "totalCount": 0}
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, list):
                return {"items": data, "totalCount": len(data), "success": True}
            if isinstance(data, dict):
                data["success"] = True
            return data
        except Exception as e:
            logger.error(f"Error fetching regularizations: {e}")
            return {"error": str(e), "success": False, "items": [], "totalCount": 0}

    async def get_pending_attendances(self, params: dict):
        try:
            resp = await self.client.get(
                f"{self.base_url}/api/attendance/regularizations/my/pending-attendances",
                params=params,
                headers=self._get_headers()

            )
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, list):
                return {"items": data, "totalCount": len(data)}
            return data
        except Exception as e:
            return {"error": str(e)}

    async def approve_regularizations(self, ids: list, approve: bool, comments: str):
        try:
            payload = {
                "regularizationIds": ids,
                "approve": approve,
                "reviewerComments": comments
            }
            resp = await self.client.post(
                f"{self.base_url}/api/attendance/regularizations/review/bulk",
                json=payload,
                headers=self._get_headers()

            )
            resp.raise_for_status()
            return {"success": True, "processed_ids": ids}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def get_regularization_types(self, is_active: bool = True, page: int = 1, page_size: int = 100):
        try:
            resp = await self.client.get(
                f"{self.base_url}/api/attendance/masters/regularization-types",
                params={
                    "isActive": is_active,
                    "page": page,
                    "pageSize": page_size,
                },
                headers=self._get_headers()
            )
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, list):
                return {"items": data, "totalCount": len(data), "success": True}
            if isinstance(data, dict) and "success" not in data:
                data["success"] = "error" not in data
            return data
        except httpx.HTTPStatusError as e:
            logger.error(f" HTTP error fetching regularization types: {e.response.status_code}")
            logger.error(f"Response body: {e.response.text}")
            return {"error": f"HTTP {e.response.status_code}", "details": e.response.text, "success": False}
        except Exception as e:
            logger.error(f" Error fetching regularization types: {e}")
            return {"error": str(e), "success": False}

    async def apply_regularization(self, regularization_data: Dict[str, Any]):
        try:
            resp = await self.client.post(
                f"{self.base_url}/api/attendance/regularizations/apply",
                json=regularization_data,
                headers=self._get_headers()
            )
            resp.raise_for_status()
            data = resp.json()
            return {"success": True, "data": data}
        except httpx.HTTPStatusError as e:
            logger.error(f" HTTP error applying regularization: {e.response.status_code}")
            logger.error(f"Response body: {e.response.text}")
            return {"error": f"HTTP {e.response.status_code}", "details": e.response.text, "success": False}
        except Exception as e:
            logger.error(f" Error applying regularization: {e}")
            return {"error": str(e), "success": False}

    async def get_wfh_history(self, payload: Dict[str, Any]):
        """Get WFH history using POST request with payload."""
        try:
            logger.info(f" Fetching WFH history with payload: {json.dumps(payload, indent=2)}")
            response = await self.client.post(
                f"{self.base_url}/api/WFH/history",
                json=payload,
                headers=self._get_headers()
            )
            logger.info(f"WFH history API response status: {response.status_code}")
            if response.status_code == 401:
                logger.error(" 401 Unauthorized - Auth token invalid")
                return {"error": "Unauthorized", "status_code": 401}
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            logger.error(f" HTTP error fetching WFH history: {e.response.status_code}")
            logger.error(f"Response body: {e.response.text}")
            return {"error": f"HTTP {e.response.status_code}", "details": e.response.text}
        except Exception as e:
            logger.error(f" Error fetching WFH history: {e}")
            return {"error": str(e)}

    async def get_wfh_by_id(self, wfh_id: int):
        """Get WFH by transaction ID."""
        try:
            response = await self.client.get(
                f"{self.base_url}/api/WFH/{wfh_id}",
                headers=self._get_headers()
            )
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f" Error fetching WFH by ID: {e}")
            return {"error": str(e)}

    async def calculate_wfh_days(self, payload: Dict[str, Any]):
        """Calculate WFH days for the given payload."""
        try:
            logger.info(f" Calculating WFH days with payload: {json.dumps(payload, indent=2)}")
            response = await self.client.post(
                f"{self.base_url}/api/WFH/calculate-wfh-days",
                json=payload,
                headers=self._get_headers()
            )
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f" Error calculating WFH days: {e}")
            return {"error": str(e)}

    async def apply_wfh(self, payload: Dict[str, Any]):
        """Apply for WFH."""
        try:
            logger.info(f" Applying WFH with payload: {json.dumps(payload, indent=2)}")
            response = await self.client.post(
                f"{self.base_url}/api/WFH/apply",
                json=payload,
                headers=self._get_headers()
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            logger.error(f" HTTP error applying WFH: {e.response.status_code}")
            logger.error(f"Response body: {e.response.text}")
            return {"error": f"HTTP {e.response.status_code}", "details": e.response.text}
        except Exception as e:
            logger.error(f" Error applying WFH: {e}")
            return {"error": str(e)}

    async def bulk_wfh_action(self, wfh_transaction_ids: List[int], status: int):
        """Bulk approve/reject WFH requests."""
        try:
            payload = {
                "wfhTransactionIds": wfh_transaction_ids,
                "status": status,
            }
            response = await self.client.post(
                f"{self.base_url}/api/WFH/bulk-action",
                json=payload,
                headers=self._get_headers()
            )
            response.raise_for_status()
            return response.json()
        except Exception as e:
            logger.error(f" Error processing bulk WFH action: {e}")
            return {"error": str(e)}

    async def get_todays_leave_records(
        self,
        scope: str = "ORGANIZATION",
        manager_id: Optional[int] = None,
        target_date: Optional[str] = None,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Retrieve today's active leave records dynamically from the portal (/api/Leave/history)."""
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
            resp = await self.client.post(url, json=payload, headers=self._get_headers(auth_token))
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
        """Retrieve today's active WFH records directly from the portal via /api/reports/special-wfh."""
        date_str = target_date or datetime.now().strftime("%Y-%m-%d")
        headers = self._get_headers(auth_token)
        url_report = f"{self.base_url}/api/reports/special-wfh"

        try:
            resp = await self.client.get(url_report, headers=headers)
            if resp.status_code == 405:
                resp = await self.client.post(url_report, json={}, headers=headers)

            if resp.status_code == 401:
                return {"success": False, "error": "HTTP 401 Unauthorized: Token expired or invalid."}

            if resp.status_code == 200:
                return {"success": True, "data": resp.json(), "target_date": date_str, "scope": scope, "endpoint": "/api/reports/special-wfh"}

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

            fb_resp = await self.client.post(url_fallback, json=payload, headers=headers)
            if fb_resp.status_code == 401:
                return {"success": False, "error": "HTTP 401 Unauthorized: Token expired or invalid."}
            fb_resp.raise_for_status()
            return {"success": True, "data": fb_resp.json(), "target_date": date_str, "scope": scope, "endpoint": "/api/WFH/history"}
        except Exception as e:
            logger.error(f"Error fetching today's WFH records: {e}")
            return {"success": False, "error": str(e), "target_date": date_str, "scope": scope}

    async def get_company_holidays(
        self,
        year: Optional[int] = None,
        upcoming_only: bool = False,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Fetch official company holidays list from the portal."""
        token = auth_token or get_current_auth_token()
        company_id = JWTHelper.get_company_id_from_token(token) or "b875bb95-e2c6-4415-bdd0-da6d8b659123"
        branch_id = JWTHelper.get_branch_id_from_token(token) or 1
        target_year = year or datetime.now().year

        headers = self._get_headers(token)
        try:
            if upcoming_only:
                url = f"{self.base_url}/api/Holiday/upcoming"
                params = {"companyId": company_id, "branchId": branch_id, "year": target_year}
                resp = await self.client.get(url, params=params, headers=headers)
                if resp.status_code == 200:
                    return {"success": True, "holidays": resp.json(), "year": target_year, "type": "upcoming"}

            # Default or fallback to full holiday calendar
            url = f"{self.base_url}/api/Holiday"
            params = {
                "companyId": company_id,
                "branchId": branch_id,
                "year": target_year,
                "pageNo": 1,
                "pageSize": 50
            }
            resp = await self.client.get(url, params=params, headers=headers)
            if resp.status_code == 401:
                return {"success": False, "error": "HTTP 401 Unauthorized: Session token expired. Please refresh token."}
            resp.raise_for_status()
            data = resp.json()
            holidays = data if isinstance(data, list) else data.get("items", [])
            return {"success": True, "holidays": holidays, "year": target_year, "type": "all"}
        except Exception as e:
            logger.error(f"Error fetching company holidays: {e}")
            return {"success": False, "error": str(e)}

    async def get_company_leave_types_catalog(self, auth_token: Optional[str] = None) -> Dict[str, Any]:
        """Fetch the official list of active leave types and short codes configured in the portal."""
        token = auth_token or get_current_auth_token()
        headers = self._get_headers(token)
        try:
            url = f"{self.base_url}/api/LeaveTypes"
            resp = await self.client.get(url, headers=headers)
            if resp.status_code == 401:
                return {"success": False, "error": "HTTP 401 Unauthorized: Session token expired."}
            resp.raise_for_status()
            return {"success": True, "leave_types": resp.json()}
        except Exception as e:
            logger.error(f"Error fetching leave types catalog: {e}")
            return {"success": False, "error": str(e)}

    async def get_new_joiners_report(
        self,
        from_date: Optional[str] = None,
        to_date: Optional[str] = None,
        page_no: int = 1,
        page_size: int = 20,
        auth_token: Optional[str] = None
    ) -> Dict[str, Any]:
        """Fetch newly joined employees from the portal reports."""
        token = auth_token or get_current_auth_token()
        headers = self._get_headers(token)
        try:
            url = f"{self.base_url}/api/reports/user-management/new-joiners"
            params: Dict[str, Any] = {"pageNo": page_no, "pageSize": page_size}
            if from_date:
                params["fromDate"] = from_date
            if to_date:
                params["toDate"] = to_date

            resp = await self.client.get(url, params=params, headers=headers)
            if resp.status_code == 200:
                return {"success": True, "data": resp.json()}

            # Try fallback to joining-today-and-future
            alt_url = f"{self.base_url}/api/preoffer-employee-detail/joining-today-and-future"
            alt_resp = await self.client.get(alt_url, params={"pageNo": 1, "pageSize": page_size}, headers=headers)
            if alt_resp.status_code == 200:
                return {"success": True, "data": alt_resp.json(), "source": "preoffer"}

            if resp.status_code == 401:
                return {"success": False, "error": "HTTP 401 Unauthorized: Session token expired."}
            return {"success": False, "error": f"Portal returned HTTP {resp.status_code}"}
        except Exception as e:
            logger.error(f"Error fetching new joiners: {e}")
            return {"success": False, "error": str(e)}

    async def get_upcoming_celebrations_summary(self, auth_token: Optional[str] = None) -> Dict[str, Any]:
        """Fetch employee celebrations (Birthdays, Work Anniversaries, Wedding Anniversaries)."""
        token = auth_token or get_current_auth_token()
        headers = self._get_headers(token)
        try:
            # Check EventGreetings sent/received
            rx_url = f"{self.base_url}/api/EventGreeting/received"
            rx_resp = await self.client.get(rx_url, headers=headers)
            received_greetings = rx_resp.json() if rx_resp.status_code == 200 else []

            tx_url = f"{self.base_url}/api/EventGreeting/sent"
            tx_resp = await self.client.get(tx_url, headers=headers)
            sent_greetings = tx_resp.json() if tx_resp.status_code == 200 else []

            return {
                "success": True,
                "received_greetings": received_greetings,
                "sent_greetings": sent_greetings,
                "today": datetime.now().strftime("%Y-%m-%d"),
            }
        except Exception as e:
            logger.error(f"Error fetching celebration summary: {e}")
            return {"success": False, "error": str(e)}


api_client = HRMSAPIClient(HRMS_API_BASE_URL)
