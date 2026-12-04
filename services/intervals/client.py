"""Strictly Read-Only Intervals API Client.

Connects to https://api.myintervals.com to track projects, tasks, milestones, and timesheets.
SECURITY GUARANTEE: This client uses ONLY HTTP GET requests. No POST, PUT, DELETE,
or data-altering endpoints are implemented or exposed.
"""

import logging
import os
import time
from typing import Any, Dict, List, Optional
import httpx

from config import Config

logger = logging.getLogger("intervals-client")


class IntervalsClient:
    """Read-only client for the Intervals REST API with connection pooling and TTL caching."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        token: Optional[str] = None,
        timeout: float = 20.0,
    ):
        self.base_url = (base_url or Config.INTERVALS_API_BASE_URL or "https://api.myintervals.com").rstrip("/")
        self.token = token or Config.INTERVALS_API_TOKEN or os.getenv("INTERVALS_API_TOKEN", "")
        self.timeout = timeout
        self._auth = (self.token, "X")
        self._headers = {"Accept": "application/json"}
        self._client: Optional[httpx.AsyncClient] = None
        self._cache: Dict[str, Dict[str, Any]] = {}
        logger.info(f"IntervalsClient initialized for base URL: {self.base_url} (Strict Read-Only Mode)")

    def _get_client(self) -> httpx.AsyncClient:
        """Return a persistent connection-pooled AsyncClient."""
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url,
                auth=self._auth,
                headers=self._headers,
                timeout=self.timeout,
                limits=httpx.Limits(max_keepalive_connections=20, max_connections=40, keepalive_expiry=60.0),
            )
        return self._client

    def _get_cached(self, key: str, ttl_seconds: float = 180.0) -> Optional[Any]:
        entry = self._cache.get(key)
        if entry and (time.time() - entry["time"] < ttl_seconds):
            return entry["data"]
        return None

    def _set_cached(self, key: str, data: Any):
        self._cache[key] = {"time": time.time(), "data": data}

    async def get_me(self) -> Dict[str, Any]:
        """Fetch the authenticated user's profile and account identity from Intervals."""
        cached = self._get_cached("me", ttl_seconds=300.0)
        if cached:
            return cached
        try:
            client = self._get_client()
            resp = await client.get("/me/")
            resp.raise_for_status()
            data = resp.json()
            me_list = data.get("me", [])
            profile = me_list[0] if isinstance(me_list, list) and me_list else data
            res = {"success": True, "data": profile}
            self._set_cached("me", res)
            return res
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error fetching Intervals profile: {e.response.status_code}")
            return {"success": False, "error": f"HTTP {e.response.status_code}", "details": e.response.text}
        except Exception as e:
            logger.error(f"Error fetching Intervals profile: {e}")
            return {"success": False, "error": str(e)}

    async def get_projects(self, active_only: bool = True, limit: int = 150) -> Dict[str, Any]:
        """Fetch ongoing projects from Intervals with 3-minute TTL caching."""
        cache_key = f"projects:{active_only}:{limit}"
        cached = self._get_cached(cache_key, ttl_seconds=180.0)
        if cached:
            return cached

        try:
            params: Dict[str, Any] = {"limit": limit}
            if active_only:
                params["active"] = "t"

            client = self._get_client()
            resp = await client.get("/project/", params=params)
            resp.raise_for_status()
            data = resp.json()
            projects = data.get("project", []) if isinstance(data, dict) else []
            total = data.get("listcount", len(projects)) if isinstance(data, dict) else len(projects)
            res = {"success": True, "projects": projects, "total_count": total}
            self._set_cached(cache_key, res)
            return res
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error fetching Intervals projects: {e.response.status_code}")
            return {"success": False, "error": f"HTTP {e.response.status_code}", "projects": []}
        except Exception as e:
            logger.error(f"Error fetching Intervals projects: {e}")
            return {"success": False, "error": str(e), "projects": []}

    async def get_project(self, project_id: int) -> Dict[str, Any]:
        """Fetch detailed information for a single project by ID."""
        cache_key = f"project:{project_id}"
        cached = self._get_cached(cache_key, ttl_seconds=180.0)
        if cached:
            return cached

        try:
            client = self._get_client()
            resp = await client.get(f"/project/{project_id}/")
            resp.raise_for_status()
            data = resp.json()
            p_val = data.get("project")
            if isinstance(p_val, list) and p_val:
                proj = p_val[0]
            elif isinstance(p_val, dict):
                proj = p_val
            else:
                proj = data
            res = {"success": True, "project": proj}
            self._set_cached(cache_key, res)
            return res
        except Exception as e:
            logger.error(f"Error fetching Intervals project #{project_id}: {e}")
            return {"success": False, "error": str(e)}

    async def get_people(self, name: Optional[str] = None, limit: int = 100) -> Dict[str, Any]:
        """Fetch list of people/users in the organization (Read-Only) with 5-minute TTL caching."""
        cache_key = f"people:{name}:{limit}"
        cached = self._get_cached(cache_key, ttl_seconds=300.0)
        if cached:
            return cached

        try:
            client = self._get_client()
            resp = await client.get("/person/", params={"limit": limit})
            resp.raise_for_status()
            data = resp.json()
            people = data.get("person", []) if isinstance(data, dict) else []
            if name:
                q = name.lower().strip()
                people = [
                    p for p in people
                    if q in f"{p.get('firstname', '')} {p.get('lastname', '')}".lower()
                ]
            res = {"success": True, "people": people, "total_count": len(people)}
            self._set_cached(cache_key, res)
            return res
        except Exception as e:
            logger.error(f"Error fetching Intervals people: {e}")
            return {"success": False, "error": str(e), "people": []}

    async def get_tasks(
        self,
        project_id: Optional[int] = None,
        person_id: Optional[int] = None,
        assignee_name: Optional[str] = None,
        search: Optional[str] = None,
        status_id: Optional[int] = None,
        limit: int = 50,
        most_recent: bool = True,
    ) -> Dict[str, Any]:
        """Fetch task records from Intervals with title/keyword search and assignee name matching (Read-Only).
        
        When most_recent is True, automatically fetches the newest page via offset pagination and sorts
        in reverse chronological order (most recent tasks first).
        """
        try:
            params: Dict[str, Any] = {"limit": min(limit, 50)}
            if project_id:
                params["projectid"] = project_id

            # If assignee_name is provided, resolve to person ID
            if assignee_name and not person_id:
                p_res = await self.get_people(name=assignee_name)
                if p_res.get("success") and p_res.get("people"):
                    matched_person = p_res["people"][0]
                    params["assigneeid"] = matched_person.get("id")
                    logger.info(f"Resolved assignee '{assignee_name}' to Person ID {matched_person.get('id')}")
                else:
                    # Token search fallback
                    all_people = await self.get_people(limit=150)
                    q_lower = assignee_name.lower().strip()
                    for p in all_people.get("people", []):
                        fn = f"{p.get('firstname', '')} {p.get('lastname', '')}".lower()
                        if q_lower in fn or any(t in fn for t in q_lower.split() if len(t) > 2):
                            params["assigneeid"] = p.get("id")
                            logger.info(f"Fuzzy resolved assignee '{assignee_name}' to Person ID {p.get('id')}")
                            break

            if person_id:
                params["assigneeid"] = person_id
            if status_id:
                params["statusid"] = status_id
            if search:
                params["search"] = search

            client = self._get_client()
            resp = await client.get("/task/", params=params)
            resp.raise_for_status()
            data = resp.json()
            tasks = data.get("task", []) if isinstance(data, dict) else []
            total = int(data.get("listcount") or len(tasks)) if isinstance(data, dict) else len(tasks)

            # MyIntervals API paginates in ASCENDING order (oldest first).
            # When most_recent is requested and total > len(tasks), fetch the latest tail page via offset.
            if most_recent and total > len(tasks):
                tail_limit = min(limit, 50)
                offset = max(0, total - tail_limit)
                params["offset"] = offset
                params["limit"] = tail_limit
                resp_tail = await client.get("/task/", params=params)
                if resp_tail.status_code == 200:
                    tail_data = resp_tail.json()
                    tail_tasks = tail_data.get("task", []) if isinstance(tail_data, dict) else []
                    if tail_tasks:
                        tasks = tail_tasks

            # Sort in reverse chronological order (most recent first)
            tasks.sort(
                key=lambda t: (
                    str(t.get("dateopen") or t.get("datecreated") or ""),
                    int(t.get("id") or 0)
                ),
                reverse=True
            )

            return {"success": True, "tasks": tasks, "total_count": total}
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error fetching Intervals tasks: {e.response.status_code}")
            return {"success": False, "error": f"HTTP {e.response.status_code}", "tasks": []}
        except Exception as e:
            logger.error(f"Error fetching Intervals tasks: {e}")
            return {"success": False, "error": str(e), "tasks": []}

    async def get_time_entries(
        self,
        date: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        person_id: Optional[int] = None,
        project_id: Optional[int] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        """Fetch logged timesheet entries from Intervals."""
        try:
            params: Dict[str, Any] = {"limit": limit}
            if date:
                params["date"] = date
            if start_date:
                params["datebegin"] = start_date
            if end_date:
                params["dateend"] = end_date
            if person_id:
                params["personid"] = person_id
            if project_id:
                params["projectid"] = project_id

            client = self._get_client()
            resp = await client.get("/time/", params=params)
            resp.raise_for_status()
            data = resp.json()
            entries = data.get("time", []) if isinstance(data, dict) else []

            # Apply date range filtering in memory to ensure resilience
            if start_date:
                entries = [e for e in entries if str(e.get("date", ""))[:10] >= start_date]
            if end_date:
                entries = [e for e in entries if str(e.get("date", ""))[:10] <= end_date]

            total = len(entries)
            return {"success": True, "time_entries": entries, "total_count": total}
        except httpx.HTTPStatusError as e:
            logger.error(f"HTTP error fetching Intervals time entries: {e.response.status_code}")
            return {"success": False, "error": f"HTTP {e.response.status_code}", "time_entries": []}
        except Exception as e:
            logger.error(f"Error fetching Intervals time entries: {e}")
            return {"success": False, "error": str(e), "time_entries": []}


    async def get_task(self, task_id: int) -> Dict[str, Any]:
        """Fetch detailed information for a single task by ID (Read-Only)."""
        try:
            client = self._get_client()
            resp = await client.get(f"/task/{task_id}/")
            resp.raise_for_status()
            data = resp.json()
            task = data.get("task", [{}])[0] if isinstance(data, dict) and data.get("task") else data
            return {"success": True, "task": task}
        except Exception as e:
            logger.error(f"Error fetching Intervals task #{task_id}: {e}")
            return {"success": False, "error": str(e)}

    async def get_task_notes(self, task_id: int, limit: int = 20) -> Dict[str, Any]:
        """Fetch comments, work notes, and status updates for a specific task (Read-Only)."""
        try:
            client = self._get_client()
            resp = await client.get("/tasknote/", params={"taskid": task_id, "limit": limit})
            resp.raise_for_status()
            data = resp.json()
            notes = data.get("tasknote", []) if isinstance(data, dict) else []
            return {"success": True, "notes": notes, "total_count": len(notes)}
        except Exception as e:
            logger.error(f"Error fetching notes for task #{task_id}: {e}")
            return {"success": False, "error": str(e), "notes": []}

    async def get_clients(self, active_only: bool = True, limit: int = 100) -> Dict[str, Any]:
        """Fetch client/customer organizations tracked in Intervals (Read-Only)."""
        try:
            params: Dict[str, Any] = {"limit": limit}
            if active_only:
                params["active"] = "t"
            client = self._get_client()
            resp = await client.get("/client/", params=params)
            resp.raise_for_status()
            data = resp.json()
            clients = data.get("client", []) if isinstance(data, dict) else []
            return {"success": True, "clients": clients, "total_count": len(clients)}
        except Exception as e:
            logger.error(f"Error fetching Intervals clients: {e}")
            return {"success": False, "error": str(e), "clients": []}

    async def get_milestones(
        self,
        project_id: Optional[int] = None,
        limit: int = 150,
        complete: Optional[bool] = None,
        most_recent: bool = True,
    ) -> Dict[str, Any]:
        """Fetch project milestones and deadlines from Intervals (Read-Only) with caching.
        When most_recent is True, fetches all milestones and prioritizes current, upcoming,
        and latest milestones.
        """
        cache_key = f"milestones:{project_id}:{limit}:{complete}:{most_recent}"
        cached = self._get_cached(cache_key, ttl_seconds=120.0)
        if cached:
            return cached

        try:
            params: Dict[str, Any] = {"limit": min(limit, 150)}
            if project_id:
                params["projectid"] = project_id
            if complete is not None:
                params["complete"] = "t" if complete else "f"

            client = self._get_client()
            resp = await client.get("/milestone/", params=params)
            resp.raise_for_status()
            data = resp.json()
            milestones = data.get("milestone", []) if isinstance(data, dict) else []
            total = int(data.get("listcount") or len(milestones)) if isinstance(data, dict) else len(milestones)

            if most_recent:
                from datetime import datetime
                today_str = datetime.now().strftime("%Y-%m-%d")

                upcoming_active = []
                overdue_active = []
                completed = []

                for m in milestones:
                    due = str(m.get("datedue") or "")[:10]
                    is_done = str(m.get("complete", "")).lower() == "t"
                    if is_done:
                        completed.append(m)
                    elif due >= today_str:
                        upcoming_active.append(m)
                    else:
                        overdue_active.append(m)

                # Upcoming active: soonest deadline first
                upcoming_active.sort(key=lambda m: (str(m.get("datedue") or "9999-99-99"), int(m.get("id") or 0)))
                # Overdue active: most recent first
                overdue_active.sort(key=lambda m: (str(m.get("datedue") or "0000-00-00"), int(m.get("id") or 0)), reverse=True)
                # Completed: most recent first
                completed.sort(key=lambda m: (str(m.get("datedue") or "0000-00-00"), int(m.get("id") or 0)), reverse=True)

                milestones = upcoming_active + overdue_active + completed

            res = {"success": True, "milestones": milestones, "total_count": total}
            self._set_cached(cache_key, res)
            return res
        except Exception as e:
            logger.error(f"Error fetching Intervals milestones: {e}")
            return {"success": False, "error": str(e), "milestones": []}


# Global singleton instance
intervals_client = IntervalsClient()

