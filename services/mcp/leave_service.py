import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from config import LEAVE_CONTEXT_TURNS, LEAVE_PERMISSION_NAMES, WFH_MEDICAL_FOLLOWUPS
from models.chat import ChatResponse
from services.utils import (
    build_attachment_follow_up,
    describe_supporting_document,
    extract_dates_from_message,
    extract_list_items,
    extract_reason_from_message,
    extract_supporting_document,
    extract_tool_error_message,
    format_date_range_text,
    is_affirmative_response,
    is_leave_intent,
    is_negative_response,
    is_wfh_intent,
    looks_like_document_payload,
    parse_leave_date_range,
    parse_tool_payload,
    reason_is_explicitly_medical,
)


def normalize_leave_type_name(leave_type_name) -> str:
    if not leave_type_name:
        return ""
    return re.sub(r"\s+", " ", leave_type_name).strip().lower()


def get_leave_state(session_store, conversation_id: str) -> Dict[str, Any]:
    return session_store.leave_application_states.setdefault(conversation_id, {})


def clear_leave_application_state(session_store, conversation_id: str):
    session_store.leave_application_states.pop(conversation_id, None)
    session_store.persist_conversation_snapshot(conversation_id)


def clear_leave_draft(session_store, conversation_id: str, preserve_last_request: bool = True):
    state = session_store.leave_application_states.get(conversation_id)
    if not state:
        return

    leave_type_map = state.get("leave_type_map")
    entitlements = state.get("entitlements")
    entitlement_year = state.get("entitlement_year")
    last_leave_request = state.get("last_leave_request") if preserve_last_request else None

    session_store.leave_application_states[conversation_id] = {}

    if leave_type_map:
        session_store.leave_application_states[conversation_id]["leave_type_map"] = leave_type_map
    if entitlements is not None:
        session_store.leave_application_states[conversation_id]["entitlements"] = entitlements
    if entitlement_year is not None:
        session_store.leave_application_states[conversation_id]["entitlement_year"] = entitlement_year
    if last_leave_request:
        session_store.leave_application_states[conversation_id]["last_leave_request"] = last_leave_request
    session_store.persist_conversation_snapshot(conversation_id)


def touch_leave_context(session_store, conversation_id: str, turns: int = LEAVE_CONTEXT_TURNS):
    state = get_leave_state(session_store, conversation_id)
    current = state.get("context_turns_left", 0)
    state["context_turns_left"] = max(current, turns)
    session_store.persist_conversation_snapshot(conversation_id)


def decrement_leave_context(session_store, conversation_id: str):
    state = get_leave_state(session_store, conversation_id)
    remaining = state.get("context_turns_left", 0)
    if remaining > 0:
        state["context_turns_left"] = remaining - 1
        session_store.persist_conversation_snapshot(conversation_id)


def store_leave_type_mapping(session_store, conversation_id: str, tool_name: str, payload: Any):
    records: List[Dict[str, Any]] = []

    if isinstance(payload, dict):
        if tool_name == "get_leave_entitlements":
            records = payload.get("entitlements") or []
        elif tool_name == "get_leave_types":
            records = payload.get("leave_types") or []
    elif isinstance(payload, list):
        records = payload

    if not isinstance(records, list) or not records:
        return

    state = session_store.leave_application_states.setdefault(conversation_id, {})
    leave_type_map = state.setdefault("leave_type_map", {})

    for record in records:
        if not isinstance(record, dict):
            continue

        leave_type_name = record.get("leaveTypeName") or record.get("name")
        leave_type_id = record.get("leaveTypeId") or record.get("id")
        if not leave_type_name or leave_type_id is None:
            continue

        try:
            normalized_name = normalize_leave_type_name(leave_type_name)
            leave_type_map[normalized_name] = {
                "leave_type_id": int(leave_type_id),
                "leave_type_name": leave_type_name,
                "balance": record.get("balance"),
                "total_allocated": record.get("totalAllocated"),
                "total_used": record.get("totalUsed"),
                "record": record,
                "source": tool_name,
            }
        except (TypeError, ValueError):
            logger.warning(
                "Skipping leave type mapping with invalid id. tool=%s name=%s id=%s",
                tool_name,
                leave_type_name,
                leave_type_id,
            )


def capture_leave_type_mappings(session_store, conversation_id: str, response_messages: List[Any]):
    for msg in response_messages:
        tool_name = getattr(msg, "name", None)
        if isinstance(msg, dict):
            tool_name = tool_name or msg.get("name")

        if tool_name not in {"get_leave_entitlements", "get_leave_types"}:
            continue

        content = getattr(msg, "content", None)
        if isinstance(msg, dict):
            content = content if content is not None else msg.get("content")

        payload = parse_tool_payload(content)
        store_leave_type_mapping(session_store, conversation_id, tool_name, payload)


class LeaveService:
    """Handles the leave-application conversational flow (view own / view team
    / approve / apply), mirroring the WFH and regularization flows."""

    def __init__(self, session_store, agent_service, permissions_service):
        self.session = session_store
        self.agent = agent_service
        self.permissions = permissions_service

    # -- state helpers --------------------------------------------------

    def clear_leave_application_state(self, conversation_id: str):
        clear_leave_application_state(self.session, conversation_id)

    def clear_leave_draft(self, conversation_id: str, preserve_last_request: bool = True):
        clear_leave_draft(self.session, conversation_id, preserve_last_request=preserve_last_request)

    def _get_leave_state(self, conversation_id: str) -> Dict[str, Any]:
        return get_leave_state(self.session, conversation_id)

    def _touch_leave_context(self, conversation_id: str):
        touch_leave_context(self.session, conversation_id)

    def _decrement_leave_context(self, conversation_id: str):
        decrement_leave_context(self.session, conversation_id)

    def capture_leave_type_mappings(self, conversation_id: str, response_messages: List[Any]):
        capture_leave_type_mappings(self.session, conversation_id, response_messages)

    # -- generic helpers --------------------------------------------------

    def _extract_entitlements(self, payload: Any) -> List[Dict[str, Any]]:
        if isinstance(payload, dict):
            entitlements = payload.get("entitlements")
            if isinstance(entitlements, list):
                return [item for item in entitlements if isinstance(item, dict)]
        return []

    def _format_balance(self, balance: Any) -> str:
        try:
            numeric_balance = float(balance)
            if numeric_balance.is_integer():
                return str(int(numeric_balance))
            return str(numeric_balance)
        except (TypeError, ValueError):
            return str(balance)

    def _format_leave_date_text(self, from_date: str, to_date: str) -> str:
        return format_date_range_text(from_date, to_date)

    def _leave_type_aliases(self, leave_type_name: str) -> List[str]:
        normalized = normalize_leave_type_name(leave_type_name)
        aliases = {normalized}
        if normalized.endswith(" leave"):
            aliases.add(normalized[:-6].strip())
        if normalized == "compensatory off":
            aliases.update({"comp off", "compensatory"})
        if normalized == "loss of pay leave":
            aliases.update({"loss of pay", "lop"})
        if normalized == "spouse birthday":
            aliases.add("spouse birthday leave")
        return sorted(aliases, key=len, reverse=True)

    def _match_leave_type_in_message(self, conversation_id: str, message: str) -> Optional[Dict[str, Any]]:
        state = self._get_leave_state(conversation_id)
        leave_type_map = state.get("leave_type_map", {})
        normalized_message = normalize_leave_type_name(message)

        entries = sorted(
            leave_type_map.values(),
            key=lambda entry: len(entry.get("leave_type_name", "")),
            reverse=True,
        )
        for entry in entries:
            leave_type_name = entry.get("leave_type_name")
            if not leave_type_name:
                continue
            for alias in self._leave_type_aliases(leave_type_name):
                if alias and alias in normalized_message:
                    return entry
        return None

    def _extract_reason_from_message(
        self, message: str, conversation_id: str, allow_plain_text: bool = False
    ) -> Optional[str]:
        return extract_reason_from_message(
            message,
            self._get_leave_state(conversation_id),
            allow_plain_text=allow_plain_text,
        )

    def _extract_dates_from_message(
        self, message: str, conversation_id: str
    ) -> tuple[Optional[str], Optional[str]]:
        return extract_dates_from_message(message, self._get_leave_state(conversation_id))

    def _get_reason_follow_ups(self, leave_type_name: str) -> Optional[List[str]]:
        normalized_name = normalize_leave_type_name(leave_type_name)
        reason_map = {
            "casual leave": ["Personal", "Family Function", "Urgent Work", "Other"],
            "sick leave": ["Medical", "Doctor Appointment", "Health Issues", "Other"],
            "compensatory off": ["Overtime Work", "Weekend Work", "Holiday Work", "Other"],
            "loss of pay leave": ["Personal", "Extended Leave", "Other"],
            "maternity leave": ["Maternity Care", "Pre-delivery", "Post-delivery", "Other"],
            "marriage leave": ["Own Marriage", "Family Marriage", "Other"],
            "paternity leave": ["Paternity Care", "Family Support", "Personal", "Other"],
        }
        return reason_map.get(normalized_name)

    def _is_leave_application_start(self, message: str) -> bool:
        normalized = re.sub(r"\s+", " ", message.strip().lower())
        if not normalized:
            return False

        keywords = (
            "apply for leave",
            "apply leave",
            "can i apply for leave",
            "i want to apply leave",
            "i want to apply for leave",
            "leave application",
        )
        return any(keyword in normalized for keyword in keywords)

    def extract_pending_leave_confirmation(self, response_text: str) -> Optional[Dict[str, Any]]:
        """Used by the chat orchestrator to detect (from the generic LLM
        agent's free-text reply) that it just asked the user to confirm a
        leave application, so the deterministic flow can take over on the
        next turn."""
        if not re.search(r"would you .*proceed|would you still like to proceed", response_text, re.IGNORECASE):
            return None

        leave_type_match = re.search(r"^\s*[-*]\s*Leave Type:\s*(.+)$", response_text, re.IGNORECASE | re.MULTILINE)
        date_match = re.search(r"^\s*[-*]\s*(?:Date|Dates|Date Range):\s*(.+)$", response_text, re.IGNORECASE | re.MULTILINE)
        reason_match = re.search(r"^\s*[-*]\s*Reason:\s*(.+)$", response_text, re.IGNORECASE | re.MULTILINE)

        if not leave_type_match or not date_match or not reason_match:
            return None

        leave_type_name = leave_type_match.group(1).strip()
        leave_reason = reason_match.group(1).strip()
        from_date, to_date = parse_leave_date_range(date_match.group(1))

        if not leave_type_name or not leave_reason or not from_date or not to_date:
            return None

        return {
            "awaiting_confirmation": True,
            "leave_type_name": leave_type_name,
            "from_date": from_date,
            "to_date": to_date,
            "leave_reason": leave_reason,
            "from_leave_day_part": 3,
            "to_leave_day_part": 3,
            "captured_from_response": response_text,
        }

    async def _fetch_leave_entitlements_for_flow(
        self,
        conversation_id: str,
        year: Optional[int] = None,
    ) -> tuple[List[Dict[str, Any]], Dict[str, Any], Dict[str, Any]]:
        if year is None:
            year = datetime.now().year

        entitlements_payload = await self.agent.invoke_tool("get_leave_entitlements", {"year": year})
        entitlements = self._extract_entitlements(entitlements_payload)
        store_leave_type_mapping(self.session, conversation_id, "get_leave_entitlements", entitlements_payload)

        state = self._get_leave_state(conversation_id)
        state["entitlements"] = entitlements
        state["entitlement_year"] = year

        tool_call_record = {
            "tool_name": "get_leave_entitlements",
            "parameters": {"year": year},
            "result": entitlements_payload,
        }
        self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)
        return entitlements, entitlements_payload, tool_call_record

    def should_handle_leave_flow(self, conversation_id: str, message: str) -> bool:
        state = self._get_leave_state(conversation_id)
        normalized_message = re.sub(r"\s+", " ", message.strip().lower())
        non_leave_context_switches = (
            "regularization",
            "attendance",
            "holiday",
        )
        if not state.get("awaiting_confirmation") and any(term in normalized_message for term in non_leave_context_switches):
            return False
        if (
            state.get("action")
            or state.get("awaiting_approval_reason")
            or state.get("awaiting_medical")
            or state.get("awaiting_medical_doc")
        ):
            return True
        if self._match_leave_action(message):
            return True
        if is_leave_intent(message):
            return True
        if state.get("context_turns_left", 0) > 0 and not is_wfh_intent(message):
            if self._infer_leave_action_from_context(message):
                return True
        if self._is_leave_application_start(message):
            return True
        if state.get("awaiting_confirmation"):
            return True
        if any(state.get(key) for key in ("leave_type_name", "from_date", "leave_reason")):
            return True
        if state.get("leave_type_map") and self._match_leave_type_in_message(conversation_id, message):
            return True
        return False

    def _infer_leave_action_from_context(self, message: str) -> Optional[str]:
        normalized = re.sub(r"\s+", " ", message.strip().lower())
        if not normalized:
            return None
        if looks_like_document_payload(message):
            return None
        if is_wfh_intent(normalized):
            return None
        if any(term in normalized for term in ("apply", "request", "submit")):
            return "apply"
        if any(term in normalized for term in ("approve", "reject", "approval", "approvals")):
            return "approve"
        if "team" in normalized:
            return "view_team"
        if any(term in normalized for term in ("view", "history", "show", "list")):
            return "view_self"
        return None

    def _match_leave_action(self, message: str) -> Optional[str]:
        normalized = re.sub(r"\s+", " ", message.strip().lower())
        if not normalized:
            return None
        if looks_like_document_payload(message):
            return None

        direct_map = {
            "apply leave": "apply",
            "apply for leave": "apply",
            "leave application": "apply",
            "view leave": "view_self",
            "view my leave": "view_self",
            "view own leave": "view_self",
            "leave history": "view_self",
            "view leave history": "view_self",
            "view team leave": "view_team",
            "view team leave history": "view_team",
            "team leave": "view_team",
            "team leave history": "view_team",
            "leave approvals": "approve",
            "approve leave": "approve",
            "reject leave": "approve",
            "approve/reject leave": "approve",
            "approve leave requests": "approve",
            "reject leave requests": "approve",
        }
        if normalized in direct_map:
            return direct_map[normalized]

        if "apply" in normalized and "leave" in normalized:
            return "apply"
        if any(term in normalized for term in ("approve", "reject")) and "leave" in normalized:
            return "approve"
        if any(term in normalized for term in ("view", "show", "list", "history")) and "leave" in normalized:
            if "team" in normalized:
                return "view_team"
            return "view_self"
        if is_leave_intent(normalized):
            return None
        return None

    def _get_leave_followups(self, permissions: set[str]) -> List[str]:
        followups: List[str] = []
        if (
            LEAVE_PERMISSION_NAMES["view_self"] in permissions
            or LEAVE_PERMISSION_NAMES["action_self"] in permissions
        ):
            followups.append("View My Leave")
        if LEAVE_PERMISSION_NAMES["action_self"] in permissions:
            followups.append("Apply Leave")
        if (
            LEAVE_PERMISSION_NAMES["view_team"] in permissions
            or LEAVE_PERMISSION_NAMES["action_approver"] in permissions
        ):
            followups.append("View Team Leave")
        if LEAVE_PERMISSION_NAMES["action_approver"] in permissions:
            followups.append("Approve/Reject Leave")
        return followups

    # -- unused in the original monolith (kept for parity; not called by
    # should_handle_leave_flow / handle_leave_flow) --------------------

    async def handle_leave_application_start(self, conversation_id: str, user_message: str) -> ChatResponse:
        year = datetime.now().year
        entitlements_payload = await self.agent.invoke_tool("get_leave_entitlements", {"year": year})
        store_leave_type_mapping(self.session, conversation_id, "get_leave_entitlements", entitlements_payload)

        entitlements = []
        if isinstance(entitlements_payload, dict):
            entitlements = entitlements_payload.get("entitlements") or []

        tool_call_record = {
            "tool_name": "get_leave_entitlements",
            "parameters": {"year": year},
            "result": entitlements_payload,
        }
        self.session.log_conversation_event(
            conversation_id,
            "tool_call",
            tool_call_record,
        )

        leave_names: List[str] = []
        for item in entitlements:
            if not isinstance(item, dict):
                continue
            leave_name = item.get("leaveTypeName")
            if leave_name and leave_name not in leave_names:
                leave_names.append(leave_name)

        if leave_names:
            response_text = "Which type of leave would you like to apply for?"
            follow_up = leave_names
        else:
            response_text = (
                f"I checked your leave entitlements for {year}, but no entitled leave types were returned for your account. "
                "I am not showing the generic system leave list because that can be wrong for your user."
            )
            follow_up = None

        self.session.add_message(conversation_id, {"role": "user", "content": user_message})
        self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
        self.session.log_conversation_event(
            conversation_id,
            "chat_turn_completed",
            {
                "path": "leave_apply_start",
                "user_message": user_message,
                "assistant_response": response_text,
                "follow_up": follow_up,
                "tool_calls_made": [tool_call_record],
            },
        )

        return ChatResponse(
            response=response_text,
            conversation_id=conversation_id,
            tool_calls_made=[tool_call_record],
            follow_up=follow_up,
        )

    async def resolve_leave_type_entry(self, conversation_id: str, leave_type_name: str) -> Optional[Dict[str, Any]]:
        normalized_name = normalize_leave_type_name(leave_type_name)
        state = self.session.leave_application_states.setdefault(conversation_id, {})
        leave_type_map = state.setdefault("leave_type_map", {})

        if normalized_name in leave_type_map:
            return leave_type_map[normalized_name]

        entitlements_payload = await self.agent.invoke_tool("get_leave_entitlements", {})
        store_leave_type_mapping(self.session, conversation_id, "get_leave_entitlements", entitlements_payload)
        leave_type_map = self.session.leave_application_states.get(conversation_id, {}).get("leave_type_map", {})
        if normalized_name in leave_type_map:
            return leave_type_map[normalized_name]

        leave_types_payload = await self.agent.invoke_tool("get_leave_types", {})
        store_leave_type_mapping(self.session, conversation_id, "get_leave_types", leave_types_payload)
        leave_type_map = self.session.leave_application_states.get(conversation_id, {}).get("leave_type_map", {})
        return leave_type_map.get(normalized_name)

    # -- core flow --------------------------------------------------

    async def apply_pending_leave_request(self, conversation_id: str, user_message: str) -> ChatResponse:
        state = self.session.leave_application_states.get(conversation_id, {})
        leave_type_name = state.get("leave_type_name")
        leave_type_id = state.get("leave_type_id")
        from_date = state.get("from_date")
        to_date = state.get("to_date")
        leave_reason = state.get("leave_reason")

        if not leave_type_name or leave_type_id is None or not from_date or not to_date or not leave_reason:
            self.clear_leave_draft(conversation_id)
            response_text = "I couldn't find a complete leave request to submit, so I did not apply anything."
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=[],
                follow_up=None,
            )

        apply_args = {
            "leave_type_id": leave_type_id,
            "from_date": from_date,
            "to_date": to_date,
            "leave_reason": leave_reason,
            "from_leave_day_part": state.get("from_leave_day_part", 3),
            "to_leave_day_part": state.get("to_leave_day_part", 3),
            "is_medical_leave": bool(state.get("is_medical_leave")),
            "leave_document": state.get("leave_document"),
        }

        tool_result = await self.agent.invoke_tool("apply_leave", apply_args)
        self.session.log_conversation_event(
            conversation_id,
            "tool_call",
            {
                "tool_name": "apply_leave",
                "parameters": apply_args,
                "result": tool_result,
            },
        )

        if tool_result.get("success"):
            status_text = None
            result_data = tool_result.get("data")
            if isinstance(result_data, dict):
                status_text = (
                    result_data.get("leaveStatusName")
                    or result_data.get("status")
                    or result_data.get("leaveStatus")
                )

            date_text = self._format_leave_date_text(from_date, to_date)
            response_text = f"Your leave application for {leave_type_name} on {date_text} has been submitted successfully."
            if status_text:
                response_text += f" It is currently {status_text}."

            state["last_leave_request"] = {
                "leave_type_name": leave_type_name,
                "leave_type_id": leave_type_id,
                "from_date": from_date,
                "to_date": to_date,
                "leave_reason": leave_reason,
                "is_medical_leave": state.get("is_medical_leave"),
                "balance": state.get("balance"),
            }
            self.clear_leave_draft(conversation_id)
        else:
            response_text = extract_tool_error_message(
                tool_result,
                "I couldn't submit your leave application. Please check the details and try again.",
            )
            state["awaiting_confirmation"] = False

        self.session.add_message(conversation_id, {"role": "user", "content": user_message})
        self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
        self.session.log_conversation_event(
            conversation_id,
            "chat_turn_completed",
            {
                "path": "deterministic_leave_apply",
                "user_message": user_message,
                "pending_leave_state": state,
                "apply_args": apply_args,
                "tool_result": tool_result,
                "assistant_response": response_text,
            },
        )

        return ChatResponse(
            response=response_text,
            conversation_id=conversation_id,
            tool_calls_made=[
                {
                    "tool_name": "apply_leave",
                    "parameters": apply_args,
                    "result": tool_result,
                }
            ],
            follow_up=None,
        )

    async def handle_leave_flow(
        self,
        conversation_id: str,
        user_message: str,
        auth_token: str,
    ) -> Optional[ChatResponse]:
        if not self.should_handle_leave_flow(conversation_id, user_message):
            return None

        state = self._get_leave_state(conversation_id)
        tool_calls_made: List[Dict[str, Any]] = []

        permissions = await self.permissions.get_permissions(auth_token, conversation_id)
        followup_actions = self._get_leave_followups(permissions)
        leave_permissions_present = sorted(
            [perm for perm in permissions if isinstance(perm, str) and perm.startswith("leave.")]
        )
        self.session.log_conversation_event(
            conversation_id,
            "leave_permission_check",
            {
                "total_permissions": len(permissions),
                "leave_permissions": leave_permissions_present,
                "required": {
                    "leave.action.self": LEAVE_PERMISSION_NAMES["action_self"] in permissions,
                    "leave.view.self": LEAVE_PERMISSION_NAMES["view_self"] in permissions,
                    "leave.view.team": LEAVE_PERMISSION_NAMES["view_team"] in permissions,
                    "leave.action.approver": LEAVE_PERMISSION_NAMES["action_approver"] in permissions,
                },
            },
        )

        if not followup_actions:
            response_text = "You don't have any leave permissions assigned for your account."
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=[],
                follow_up=None,
            )

        matched_action = self._match_leave_action(user_message)
        if not matched_action and state.get("context_turns_left", 0) > 0 and not is_wfh_intent(user_message):
            inferred_action = self._infer_leave_action_from_context(user_message)
            if inferred_action:
                matched_action = inferred_action
                self._decrement_leave_context(conversation_id)

        if matched_action and matched_action != state.get("action"):
            self.clear_leave_draft(conversation_id, preserve_last_request=True)
            state = self._get_leave_state(conversation_id)
            state["action"] = matched_action
        elif matched_action:
            state["action"] = matched_action

        has_apply_state = any(
            state.get(key) for key in ("leave_type_name", "from_date", "leave_reason", "awaiting_confirmation")
        )
        current_year = datetime.now().year
        matched_leave_type = None
        if not state.get("action") and not has_apply_state:
            if state.get("entitlement_year") != current_year or not state.get("leave_type_map"):
                entitlements, _, entitlement_tool_call = await self._fetch_leave_entitlements_for_flow(
                    conversation_id,
                    year=current_year,
                )
                tool_calls_made.append(entitlement_tool_call)
            matched_leave_type = self._match_leave_type_in_message(conversation_id, user_message)
            if matched_leave_type:
                state["action"] = "apply"
            else:
                response_text = "What would you like to do with leave?"
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                self._touch_leave_context(conversation_id)
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=followup_actions,
                )

        action = state.get("action")
        normalized_message = re.sub(r"\s+", " ", user_message.strip().lower())

        if action == "view_self":
            if (
                LEAVE_PERMISSION_NAMES["view_self"] not in permissions
                and LEAVE_PERMISSION_NAMES["action_self"] not in permissions
            ):
                response_text = "You don't have permission to view your leave records."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=followup_actions,
                )

            status = None
            if "pending" in normalized_message:
                status = 0
            elif "approved" in normalized_message:
                status = 1
            elif "rejected" in normalized_message:
                status = 2
            elif "revoked" in normalized_message:
                status = 3
            elif "withdrawn" in normalized_message:
                status = 4

            tool_args = {"status": status} if status is not None else {}
            tool_result = await self.agent.invoke_tool("get_leave_history", tool_args)
            tool_call_record = {
                "tool_name": "get_leave_history",
                "parameters": tool_args,
                "result": tool_result,
            }
            tool_calls_made.append(tool_call_record)
            self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

            if isinstance(tool_result, dict) and tool_result.get("error"):
                response_text = extract_tool_error_message(
                    tool_result,
                    "I couldn't fetch your leave records. Please try again.",
                )
                self.clear_leave_draft(conversation_id, preserve_last_request=True)
                self._touch_leave_context(conversation_id)
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                self.session.log_conversation_event(
                    conversation_id,
                    "chat_turn_completed",
                    {
                        "path": "leave_view_self",
                        "user_message": user_message,
                        "assistant_response": response_text,
                        "tool_calls_made": tool_calls_made,
                    },
                )
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=None,
                )

            items = extract_list_items(tool_result)
            if not items:
                response_text = "No leave records were found for the current month."
            else:
                lines = ["Here are your leave records for the current month:"]
                for idx, item in enumerate(items, start=1):
                    date_text = self._format_leave_date_text(
                        item.get("fromDate") or item.get("from_date"),
                        item.get("toDate") or item.get("to_date"),
                    )
                    leave_type = (
                        item.get("leaveTypeName")
                        or item.get("leaveType")
                        or item.get("leave_type_name")
                        or "Leave"
                    )
                    status_name = (
                        item.get("leaveStatusName")
                        or item.get("statusName")
                        or item.get("status")
                        or "N/A"
                    )
                    lines.append(f"{idx}. {leave_type} | {date_text} | {status_name}")
                response_text = "\n".join(lines)

            self.clear_leave_draft(conversation_id, preserve_last_request=True)
            self._touch_leave_context(conversation_id)
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "leave_view_self",
                    "user_message": user_message,
                    "assistant_response": response_text,
                    "tool_calls_made": tool_calls_made,
                },
            )
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=None,
            )

        if action == "view_team":
            if (
                LEAVE_PERMISSION_NAMES["view_team"] not in permissions
                and LEAVE_PERMISSION_NAMES["action_approver"] not in permissions
            ):
                response_text = "You don't have permission to view team leave requests."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=followup_actions,
                )

            tool_result = await self.agent.invoke_tool("get_leave_approvals", {"status": 0})
            tool_call_record = {
                "tool_name": "get_leave_approvals",
                "parameters": {"status": 0},
                "result": tool_result,
            }
            tool_calls_made.append(tool_call_record)
            self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

            if isinstance(tool_result, dict) and tool_result.get("error"):
                response_text = extract_tool_error_message(
                    tool_result,
                    "I couldn't fetch team leave requests. Please try again.",
                )
                self.clear_leave_draft(conversation_id, preserve_last_request=True)
                self._touch_leave_context(conversation_id)
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                self.session.log_conversation_event(
                    conversation_id,
                    "chat_turn_completed",
                    {
                        "path": "leave_view_team",
                        "user_message": user_message,
                        "assistant_response": response_text,
                        "tool_calls_made": tool_calls_made,
                    },
                )
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=None,
                )

            items = extract_list_items(tool_result)
            if not items:
                response_text = "No team leave requests were found for the current month."
            else:
                lines = ["Here are your team leave requests for the current month:"]
                for idx, item in enumerate(items, start=1):
                    date_text = self._format_leave_date_text(
                        item.get("fromDate") or item.get("from_date"),
                        item.get("toDate") or item.get("to_date"),
                    )
                    employee_name = (
                        item.get("employeeName")
                        or item.get("employeeFullName")
                        or item.get("empName")
                        or item.get("userName")
                        or "Employee"
                    )
                    leave_type = (
                        item.get("leaveTypeName")
                        or item.get("leaveType")
                        or item.get("leave_type_name")
                        or "Leave"
                    )
                    status_name = (
                        item.get("leaveStatusName")
                        or item.get("statusName")
                        or item.get("status")
                        or "N/A"
                    )
                    lines.append(f"{idx}. {employee_name} | {date_text} | {leave_type} | {status_name}")
                response_text = "\n".join(lines)

            next_followups = None
            if LEAVE_PERMISSION_NAMES["action_approver"] in permissions:
                next_followups = ["Approve/Reject Leave"]

            self.clear_leave_draft(conversation_id, preserve_last_request=True)
            self._touch_leave_context(conversation_id)
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "leave_view_team",
                    "user_message": user_message,
                    "assistant_response": response_text,
                    "tool_calls_made": tool_calls_made,
                },
            )
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=next_followups,
            )

        if action == "approve":
            if LEAVE_PERMISSION_NAMES["action_approver"] not in permissions:
                response_text = "You don't have permission to approve or reject leave requests."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=followup_actions,
                )

            normalized_message = user_message.strip().lower()
            if state.get("awaiting_approval_reason"):
                if is_negative_response(normalized_message):
                    self.clear_leave_draft(conversation_id, preserve_last_request=True)
                    response_text = "Okay, I won't process those leave approvals."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=None,
                    )

                reason_text = user_message.strip().strip(" .")
                if normalized_message in {"skip", "no reason", "n/a", "na"}:
                    reason_text = ""

                pending_ids = state.get("pending_action_ids") or []
                pending_action = state.get("pending_action")
                if not pending_ids or pending_action not in {"approve", "reject"}:
                    self.clear_leave_draft(conversation_id, preserve_last_request=True)
                    response_text = "I couldn't find any pending leave approvals to process."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=None,
                    )

                status_value = 1 if pending_action == "approve" else 2
                tool_result = await self.agent.invoke_tool(
                    "bulk_leave_action",
                    {"leave_transaction_ids": pending_ids, "status": status_value},
                )
                tool_call_record = {
                    "tool_name": "bulk_leave_action",
                    "parameters": {"leave_transaction_ids": pending_ids, "status": status_value},
                    "result": tool_result,
                }
                tool_calls_made.append(tool_call_record)
                self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

                if isinstance(tool_result, dict) and tool_result.get("error"):
                    response_text = extract_tool_error_message(
                        tool_result,
                        "I couldn't process the leave approvals. Please try again.",
                    )
                else:
                    action_word = "approved" if status_value == 1 else "rejected"
                    response_text = f"Successfully {action_word} {len(pending_ids)} leave request(s)."
                    if reason_text:
                        response_text += f" Reason noted: {reason_text}"

                self.clear_leave_draft(conversation_id, preserve_last_request=True)
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                self.session.log_conversation_event(
                    conversation_id,
                    "chat_turn_completed",
                    {
                        "path": "leave_approval_submit",
                        "user_message": user_message,
                        "assistant_response": response_text,
                        "tool_calls_made": tool_calls_made,
                        "reason": reason_text,
                    },
                )
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=None,
                )

            match = re.search(r"\b(approve|reject)\s+#?(\d+)\b", normalized_message)
            if match:
                action_word = match.group(1)
                sno = int(match.group(2))
                pending_items = state.get("pending_approvals") or []
                if sno < 1 or sno > len(pending_items):
                    response_text = f"SNo {sno} is out of range. Please choose a valid SNo."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=None,
                    )
                target = pending_items[sno - 1]
                leave_id = (
                    target.get("leaveTransactionId")
                    or target.get("leaveId")
                    or target.get("id")
                )
                if not isinstance(leave_id, int):
                    response_text = f"I couldn't find a valid leave request for SNo {sno}."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=None,
                    )

                state["pending_action"] = "approve" if action_word == "approve" else "reject"
                state["pending_action_ids"] = [leave_id]
                state["awaiting_approval_reason"] = True
                response_text = (
                    f"Please provide a reason (optional) to {action_word} SNo {sno}. "
                    "You can type a reason or say 'skip'."
                )
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=None,
                )

            if normalized_message in {"approve all", "approve all pending"}:
                action_word = "approve"
            elif normalized_message in {"reject all", "reject all pending"}:
                action_word = "reject"
            else:
                action_word = None

            if action_word:
                pending_ids = [
                    item.get("leaveTransactionId") or item.get("leaveId") or item.get("id")
                    for item in (state.get("pending_approvals") or [])
                    if isinstance(item, dict)
                ]
                pending_ids = [pid for pid in pending_ids if isinstance(pid, int)]
                if not pending_ids:
                    response_text = "I couldn't find any pending leave approvals to process."
                else:
                    state["pending_action"] = action_word
                    state["pending_action_ids"] = pending_ids
                    state["awaiting_approval_reason"] = True
                    response_text = (
                        f"Please provide a reason (optional) to {action_word} {len(pending_ids)} leave request(s). "
                        "You can type a reason or say 'skip'."
                    )
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=None,
                )

            if state.get("pending_approvals"):
                id_only_match = re.search(r"\b(\d+)\b", normalized_message)
                if id_only_match:
                    sno = int(id_only_match.group(1))
                    response_text = f"Do you want to approve or reject SNo {sno}?"
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=[f"Approve {sno}", f"Reject {sno}"],
                    )

            tool_result = await self.agent.invoke_tool("get_leave_approvals", {"status": 0})
            tool_call_record = {
                "tool_name": "get_leave_approvals",
                "parameters": {"status": 0},
                "result": tool_result,
            }
            tool_calls_made.append(tool_call_record)
            self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

            if isinstance(tool_result, dict) and tool_result.get("error"):
                response_text = extract_tool_error_message(
                    tool_result,
                    "I couldn't fetch pending leave approvals. Please try again.",
                )
                state["pending_approvals"] = []
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                self.session.log_conversation_event(
                    conversation_id,
                    "chat_turn_completed",
                    {
                        "path": "leave_approval_list",
                        "user_message": user_message,
                        "assistant_response": response_text,
                        "tool_calls_made": tool_calls_made,
                    },
                )
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=None,
                )

            items = extract_list_items(tool_result)
            state["pending_approvals"] = items
            if not items:
                response_text = "There are no pending leave requests to approve."
                follow_up = None
            else:
                lines = ["Here are the pending leave requests:"]
                for idx, item in enumerate(items, start=1):
                    date_text = self._format_leave_date_text(
                        item.get("fromDate") or item.get("from_date"),
                        item.get("toDate") or item.get("to_date"),
                    )
                    employee_name = (
                        item.get("employeeName")
                        or item.get("employeeFullName")
                        or item.get("empName")
                        or item.get("userName")
                        or "Employee"
                    )
                    leave_type = (
                        item.get("leaveTypeName")
                        or item.get("leaveType")
                        or item.get("leave_type_name")
                        or "Leave"
                    )
                    status_name = (
                        item.get("leaveStatusName")
                        or item.get("statusName")
                        or item.get("status")
                        or "N/A"
                    )
                    lines.append(f"{idx}. {employee_name} | {date_text} | {leave_type} | {status_name}")
                lines.append("")
                lines.append("Which SNo would you like to approve or reject?")
                response_text = "\n".join(lines)

                follow_up = ["Approve All", "Reject All"]
                for idx in range(1, len(items) + 1):
                    follow_up.append(f"Approve {idx}")
                    follow_up.append(f"Reject {idx}")

            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "leave_approval_list",
                    "user_message": user_message,
                    "assistant_response": response_text,
                    "tool_calls_made": tool_calls_made,
                },
            )
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=follow_up,
            )

        if LEAVE_PERMISSION_NAMES["action_self"] not in permissions:
            response_text = "You don't have permission to apply for leave."
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=followup_actions,
            )

        if state.get("entitlement_year") != current_year or not state.get("leave_type_map"):
            entitlements, _, entitlement_tool_call = await self._fetch_leave_entitlements_for_flow(
                conversation_id,
                year=current_year,
            )
            tool_calls_made.append(entitlement_tool_call)
        else:
            entitlements = state.get("entitlements") or []

        matched_leave_type = matched_leave_type or self._match_leave_type_in_message(conversation_id, user_message)
        extracted_from_date, extracted_to_date = self._extract_dates_from_message(user_message, conversation_id)
        skip_reason = bool(state.get("awaiting_medical") or state.get("awaiting_medical_doc"))
        extracted_reason = None
        if not skip_reason:
            extracted_reason = self._extract_reason_from_message(
                user_message,
                conversation_id,
                allow_plain_text=bool(state.get("leave_type_name") and state.get("from_date")),
            )

        if state.get("awaiting_confirmation"):
            if matched_leave_type or extracted_from_date or extracted_reason:
                state["awaiting_confirmation"] = False
            elif is_affirmative_response(user_message):
                return await self.apply_pending_leave_request(conversation_id, user_message)
            elif is_negative_response(user_message):
                self.clear_leave_draft(conversation_id)
                response_text = "I cancelled that leave application."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                self.session.log_conversation_event(
                    conversation_id,
                    "chat_turn_completed",
                    {
                        "path": "leave_apply_cancelled",
                        "user_message": user_message,
                        "assistant_response": response_text,
                    },
                )
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=None,
                )
            else:
                response_text = "Please confirm whether you want me to submit that leave application."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=["Yes, Apply", "No, Cancel"],
                )

        if matched_leave_type:
            state["leave_type_name"] = matched_leave_type["leave_type_name"]
            state["leave_type_id"] = matched_leave_type["leave_type_id"]
            state["balance"] = matched_leave_type.get("balance")
            state["total_allocated"] = matched_leave_type.get("total_allocated")
            state["total_used"] = matched_leave_type.get("total_used")
            state["selected_leave_record"] = matched_leave_type.get("record")

        if "same date" in normalized_message and not extracted_from_date:
            extracted_from_date = state.get("from_date")
            extracted_to_date = state.get("to_date")
        if "same reason" in normalized_message and not extracted_reason:
            extracted_reason = state.get("leave_reason")

        if extracted_from_date and extracted_to_date:
            state["from_date"] = extracted_from_date
            state["to_date"] = extracted_to_date

        if extracted_reason:
            state["leave_reason"] = extracted_reason
            if reason_is_explicitly_medical(extracted_reason):
                state["is_medical_leave"] = True
                state["awaiting_medical"] = False

        if not state.get("leave_type_name"):
            leave_names = [item.get("leaveTypeName") for item in entitlements if item.get("leaveTypeName")]
            if leave_names:
                response_text = "Which type of leave would you like to apply for?"
                follow_up = leave_names
            else:
                response_text = (
                    f"I checked your leave entitlements for {current_year}, but no entitled leave types were returned for your account. "
                    "I am not showing the generic system leave list because that can be wrong for your user."
                )
                follow_up = None

            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "leave_apply_select_type",
                    "user_message": user_message,
                    "assistant_response": response_text,
                    "follow_up": follow_up,
                    "tool_calls_made": tool_calls_made,
                },
            )
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=follow_up,
            )

        if not state.get("from_date") or not state.get("to_date"):
            balance_text = ""
            if state.get("balance") is not None:
                balance_text = (
                    f" You currently have **{self._format_balance(state.get('balance'))} day(s)** available "
                    f"for {state['leave_type_name']}."
                )
            response_text = (
                f"{balance_text} When would you like to apply {state['leave_type_name']}? "
                "You can type a single date like 'March 5 2026' or a range like 'March 5 to March 6 2026'."
            ).strip()
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "leave_apply_select_date",
                    "user_message": user_message,
                    "assistant_response": response_text,
                    "leave_state": {
                        "leave_type_name": state.get("leave_type_name"),
                        "leave_type_id": state.get("leave_type_id"),
                        "balance": state.get("balance"),
                    },
                },
            )
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=None,
            )

        if not state.get("leave_reason"):
            response_text = f"What is the reason for your {state['leave_type_name']} on {self._format_leave_date_text(state['from_date'], state['to_date'])}?"
            follow_up = self._get_reason_follow_ups(state["leave_type_name"])
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "leave_apply_select_reason",
                    "user_message": user_message,
                    "assistant_response": response_text,
                    "follow_up": follow_up,
                    "leave_state": {
                        "leave_type_name": state.get("leave_type_name"),
                        "from_date": state.get("from_date"),
                        "to_date": state.get("to_date"),
                    },
                },
            )
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=follow_up,
            )

        if state.get("awaiting_medical"):
            if is_affirmative_response(user_message):
                state["is_medical_leave"] = True
                state["awaiting_medical"] = False
            elif is_negative_response(user_message):
                state["is_medical_leave"] = False
                state["leave_document"] = None
                state["awaiting_medical"] = False
            else:
                response_text = "Is this a medical leave request? Please reply Yes or No."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=WFH_MEDICAL_FOLLOWUPS,
                )

        if state.get("leave_reason") and state.get("is_medical_leave") is None:
            state["awaiting_medical"] = True
            response_text = "Is this a medical leave request?"
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=WFH_MEDICAL_FOLLOWUPS,
            )

        if state.get("awaiting_medical_doc"):
            document_value, document_error = extract_supporting_document(
                user_message,
                label="medical document",
            )
            if document_value:
                state["leave_document"] = document_value
                state["awaiting_medical_doc"] = False
            elif document_error:
                response_text = document_error
                follow_up = build_attachment_follow_up()
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                self.session.log_conversation_event(
                    conversation_id,
                    "chat_turn_completed",
                    {
                        "path": "leave_apply_request_medical_doc",
                        "user_message": user_message,
                        "assistant_response": response_text,
                        "follow_up": follow_up,
                    },
                )
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=follow_up,
                )
            else:
                response_text = (
                    "Please provide the medical document as a file name, URL, raw base64 string, "
                    "or base64 data URI."
                )
                follow_up = build_attachment_follow_up()
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                self.session.log_conversation_event(
                    conversation_id,
                    "chat_turn_completed",
                    {
                        "path": "leave_apply_request_medical_doc",
                        "user_message": user_message,
                        "assistant_response": response_text,
                        "follow_up": follow_up,
                    },
                )
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=follow_up,
                )

        if state.get("is_medical_leave") is True and not state.get("leave_document"):
            state["awaiting_medical_doc"] = True
            response_text = (
                "Please provide the medical document as a file name, URL, raw base64 string, "
                "or base64 data URI."
            )
            follow_up = build_attachment_follow_up()
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "leave_apply_request_medical_doc",
                    "user_message": user_message,
                    "assistant_response": response_text,
                    "follow_up": follow_up,
                },
            )
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=follow_up,
            )

        calculate_args = {
            "leave_type_id": state["leave_type_id"],
            "from_date": state["from_date"],
            "to_date": state["to_date"],
            "from_leave_day_part": state.get("from_leave_day_part", 3),
            "to_leave_day_part": state.get("to_leave_day_part", 3),
        }
        calculation_result = await self.agent.invoke_tool("calculate_leave_days", calculate_args)
        calculation_tool_call = {
            "tool_name": "calculate_leave_days",
            "parameters": calculate_args,
            "result": calculation_result,
        }
        tool_calls_made.append(calculation_tool_call)
        self.session.log_conversation_event(conversation_id, "tool_call", calculation_tool_call)

        state["calculation"] = calculation_result

        if isinstance(calculation_result, dict) and calculation_result.get("error"):
            error_message = extract_tool_error_message(
                calculation_result,
                "Please check the dates and try again.",
            )
            response_text = (
                f"I couldn't validate {state['leave_type_name']} for {self._format_leave_date_text(state['from_date'], state['to_date'])}. "
                f"{error_message}"
            )
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "leave_apply_calculation_error",
                    "user_message": user_message,
                    "assistant_response": response_text,
                    "tool_calls_made": tool_calls_made,
                    "leave_state": {
                        "leave_type_name": state.get("leave_type_name"),
                        "leave_type_id": state.get("leave_type_id"),
                        "balance": state.get("balance"),
                        "from_date": state.get("from_date"),
                        "to_date": state.get("to_date"),
                    },
                },
            )
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=None,
            )

        total_leave_days = calculation_result.get("totalLeaveDays")
        exceeding_days = calculation_result.get("exceedingDays") or 0
        balance_value = state.get("balance")
        is_exceeding_balance = bool(calculation_result.get("isExceedingBalance")) or bool(exceeding_days)
        if not is_exceeding_balance and balance_value is not None and total_leave_days is not None:
            try:
                is_exceeding_balance = float(total_leave_days) > float(balance_value)
            except (TypeError, ValueError):
                pass

        response_lines: List[str] = []
        if balance_value is not None:
            response_lines.append(
                f"You currently have **{self._format_balance(balance_value)} day(s)** available for {state['leave_type_name']}."
            )

        if is_exceeding_balance:
            response_lines.append(
                f"This selection covers **{total_leave_days} day(s)** and exceeds your available balance. "
                f"The excess will be treated as **Loss Of Pay**."
            )

        response_lines.extend(
            [
                "Please confirm your leave application:",
                f"- **Leave Type**: {state['leave_type_name']}",
                f"- **Date**: {self._format_leave_date_text(state['from_date'], state['to_date'])}",
                f"- **Reason**: {state['leave_reason']}",
            ]
        )
        if state.get("is_medical_leave") is not None:
            response_lines.append(
                f"- **Medical**: {'Yes' if state.get('is_medical_leave') else 'No'}"
            )
        if state.get("leave_document"):
            response_lines.append(
                f"- **Medical Document**: {describe_supporting_document(state.get('leave_document'))}"
            )
        response_lines.append("")
        response_lines.append("Would you like to proceed with this application?")
        response_text = "\n".join(response_lines)

        state["awaiting_confirmation"] = True
        state["last_leave_request"] = {
            "leave_type_name": state.get("leave_type_name"),
            "leave_type_id": state.get("leave_type_id"),
            "from_date": state.get("from_date"),
            "to_date": state.get("to_date"),
            "leave_reason": state.get("leave_reason"),
            "is_medical_leave": state.get("is_medical_leave"),
            "balance": state.get("balance"),
        }

        self.session.add_message(conversation_id, {"role": "user", "content": user_message})
        self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
        self.session.log_conversation_event(
            conversation_id,
            "chat_turn_completed",
            {
                "path": "leave_apply_confirm",
                "user_message": user_message,
                "assistant_response": response_text,
                "tool_calls_made": tool_calls_made,
                "leave_state": {
                    "leave_type_name": state.get("leave_type_name"),
                    "leave_type_id": state.get("leave_type_id"),
                    "balance": state.get("balance"),
                    "from_date": state.get("from_date"),
                    "to_date": state.get("to_date"),
                    "leave_reason": state.get("leave_reason"),
                    "is_medical_leave": state.get("is_medical_leave"),
                    "calculation": calculation_result,
                },
            },
        )
        return ChatResponse(
            response=response_text,
            conversation_id=conversation_id,
            tool_calls_made=tool_calls_made,
            follow_up=["Yes, Apply", "No, Cancel"],
        )
