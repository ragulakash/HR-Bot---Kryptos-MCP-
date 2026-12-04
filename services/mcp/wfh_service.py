import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from config import (
    WFH_CONTEXT_TURNS,
    WFH_DATE_FOLLOWUPS,
    WFH_DAY_PART_FOLLOWUPS,
    WFH_MEDICAL_FOLLOWUPS,
    WFH_PERMISSION_NAMES,
    WFH_REASON_FOLLOWUPS,
)
from models.chat import ChatResponse
from services.utils import (
    build_attachment_follow_up,
    describe_supporting_document,
    extract_list_items,
    extract_supporting_document,
    extract_tool_error_message,
    format_date_range_text,
    is_affirmative_response,
    is_leave_intent,
    is_negative_response,
    is_wfh_intent,
    looks_like_document_payload,
    parse_date_token,
    parse_leave_date_range,
    reason_is_explicitly_medical,
)


def get_wfh_state(session_store, conversation_id: str) -> Dict[str, Any]:
    return session_store.wfh_states.setdefault(conversation_id, {})


def clear_wfh_application_state(session_store, conversation_id: str):
    session_store.wfh_states.pop(conversation_id, None)
    session_store.persist_conversation_snapshot(conversation_id)


def clear_wfh_state(session_store, conversation_id: str, preserve_last_request: bool = True):
    state = session_store.wfh_states.get(conversation_id)
    if not state:
        return

    last_request = state.get("last_wfh_request") if preserve_last_request else None
    session_store.wfh_states[conversation_id] = {}
    if last_request:
        session_store.wfh_states[conversation_id]["last_wfh_request"] = last_request
    session_store.persist_conversation_snapshot(conversation_id)


def touch_wfh_context(session_store, conversation_id: str, turns: int = WFH_CONTEXT_TURNS):
    state = get_wfh_state(session_store, conversation_id)
    current = state.get("context_turns_left", 0)
    state["context_turns_left"] = max(current, turns)
    session_store.persist_conversation_snapshot(conversation_id)


def decrement_wfh_context(session_store, conversation_id: str):
    state = get_wfh_state(session_store, conversation_id)
    remaining = state.get("context_turns_left", 0)
    if remaining > 0:
        state["context_turns_left"] = remaining - 1
        session_store.persist_conversation_snapshot(conversation_id)


class WfhService:
    """Handles the work-from-home conversational flow (view own / view team /
    approve / apply), mirroring the leave and regularization flows."""

    def __init__(self, session_store, agent_service, permissions_service):
        self.session = session_store
        self.agent = agent_service
        self.permissions = permissions_service

    def clear_wfh_application_state(self, conversation_id: str):
        clear_wfh_application_state(self.session, conversation_id)

    def _get_wfh_state(self, conversation_id: str) -> Dict[str, Any]:
        return get_wfh_state(self.session, conversation_id)

    def _clear_wfh_state(self, conversation_id: str, preserve_last_request: bool = True):
        clear_wfh_state(self.session, conversation_id, preserve_last_request=preserve_last_request)

    def _touch_wfh_context(self, conversation_id: str):
        touch_wfh_context(self.session, conversation_id)

    def _decrement_wfh_context(self, conversation_id: str):
        decrement_wfh_context(self.session, conversation_id)

    def _infer_wfh_action_from_context(self, message: str) -> Optional[str]:
        normalized = re.sub(r"\s+", " ", message.strip().lower())
        if not normalized:
            return None
        if looks_like_document_payload(message):
            return None
        if "leave" in normalized:
            return None
        if any(term in normalized for term in ("apply", "request", "submit")):
            return "apply"
        if any(term in normalized for term in ("approve", "reject")):
            return "approve"
        return None

    def _parse_wfh_day_part_token(self, text: str) -> Optional[int]:
        normalized = re.sub(r"\s+", " ", text.strip().lower())
        if not normalized:
            return None

        if any(term in normalized for term in ("first half", "1st half", "morning", "forenoon")):
            return 1
        if any(term in normalized for term in ("second half", "2nd half", "afternoon")):
            return 2
        if any(term in normalized for term in ("full day", "full-day", "whole day", "wholeday")):
            return 3

        return None

    def _extract_wfh_day_parts(self, message: str, state: Dict[str, Any]) -> Dict[str, Any]:
        normalized = re.sub(r"\s+", " ", message.strip().lower())
        result = {"from_part": None, "to_part": None, "needs_choice": False}
        if not normalized:
            return result

        if state.get("awaiting_day_part"):
            part = self._parse_wfh_day_part_token(normalized)
            if part is not None:
                result["from_part"] = part
                result["to_part"] = part
                return result
            result["needs_choice"] = True
            return result

        range_match = re.search(
            r"(first half|second half|full day|full-day|morning|afternoon)\s*(?:to|-|through)\s*"
            r"(first half|second half|full day|full-day|morning|afternoon)",
            normalized,
        )
        if range_match:
            from_part = self._parse_wfh_day_part_token(range_match.group(1))
            to_part = self._parse_wfh_day_part_token(range_match.group(2))
            if from_part is not None and to_part is not None:
                result["from_part"] = from_part
                result["to_part"] = to_part
                return result

        single_part = self._parse_wfh_day_part_token(normalized)
        if single_part is not None:
            result["from_part"] = single_part
            result["to_part"] = single_part
            return result

        if any(term in normalized for term in ("half day", "half-day", "halfday")):
            result["needs_choice"] = True

        return result

    def _format_wfh_day_part(self, day_part: Optional[int]) -> str:
        return {
            1: "First Half",
            2: "Second Half",
            3: "Full Day",
        }.get(day_part, "N/A")

    def _extract_emergency_contact(self, message: str) -> Optional[str]:
        digits = re.sub(r"\D", "", message or "")
        if 10 <= len(digits) <= 15:
            return digits
        return None

    def _extract_wfh_reason_document(self, message: str) -> tuple[Optional[str], Optional[str]]:
        return extract_supporting_document(message, label="medical document")

    def _extract_wfh_reason(
        self,
        message: str,
        state: Dict[str, Any],
        allow_plain_text: bool = False,
    ) -> Optional[str]:
        normalized_message = message.strip()
        if not normalized_message:
            return None
        normalized_lower = re.sub(r"\s+", " ", normalized_message.strip().lower())
        if normalized_lower in {
            "first half",
            "1st half",
            "second half",
            "2nd half",
            "full day",
            "full-day",
            "half day",
            "half-day",
            "morning",
            "afternoon",
        }:
            return None

        last_request = state.get("last_wfh_request") or {}
        current_reason = state.get("reason") or last_request.get("reason")

        if re.search(r"\bsame reason\b", normalized_message, re.IGNORECASE):
            return current_reason

        patterns = [
            r"\bdue to\b\s*(.+)$",
            r"\breason(?:\s+is)?\s*[:\-]?\s*(.+)$",
        ]
        for pattern in patterns:
            match = re.search(pattern, normalized_message, re.IGNORECASE)
            if match:
                reason = match.group(1).strip(" .")
                return reason or None

        if allow_plain_text:
            if is_affirmative_response(normalized_message) or is_negative_response(normalized_message):
                return None
            plain_reason = normalized_message.strip(" .")
            return plain_reason or None

        return None

    def _extract_wfh_dates(
        self,
        message: str,
        state: Dict[str, Any],
    ) -> tuple[Optional[str], Optional[str]]:
        normalized_message = message.strip()
        last_request = state.get("last_wfh_request") or {}

        normalized_lower = re.sub(r"\s+", " ", normalized_message.strip().lower())
        if normalized_lower in {"today", "tomorrow", "day after tomorrow"}:
            base_date = datetime.now().date()
            if normalized_lower == "tomorrow":
                base_date = base_date + timedelta(days=1)
            elif normalized_lower == "day after tomorrow":
                base_date = base_date + timedelta(days=2)
            iso_date = base_date.strftime("%Y-%m-%d")
            return iso_date, iso_date

        if re.search(r"\bsame date\b", normalized_message, re.IGNORECASE):
            from_date = state.get("from_date") or last_request.get("from_date")
            to_date = state.get("to_date") or last_request.get("to_date")
            return from_date, to_date

        message_without_reason = re.sub(
            r"\b(?:due to|reason(?:\s+is)?)\b.*$",
            "",
            normalized_message,
            flags=re.IGNORECASE,
        ).strip(" ,.")

        range_from_full_message = parse_leave_date_range(message_without_reason)
        if all(range_from_full_message):
            return range_from_full_message

        month_pattern = (
            r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
            r"jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
        )
        token_patterns = [
            rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+{month_pattern}\s+\d{{4}}\b",
            rf"\b{month_pattern}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,\s*\d{{4}}|\s+\d{{4}})?\b",
            r"\b\d{4}-\d{2}-\d{2}\b",
        ]

        extracted_dates: List[str] = []
        for pattern in token_patterns:
            for match in re.finditer(pattern, message_without_reason, re.IGNORECASE):
                parsed_date = parse_date_token(match.group(0))
                if parsed_date and parsed_date not in extracted_dates:
                    extracted_dates.append(parsed_date)

        if len(extracted_dates) >= 2:
            return extracted_dates[0], extracted_dates[1]
        if len(extracted_dates) == 1:
            return extracted_dates[0], extracted_dates[0]

        return None, None

    def _normalize_date_value(self, value: Any) -> Optional[str]:
        if not value:
            return None
        if isinstance(value, datetime):
            return value.strftime("%Y-%m-%d")
        if isinstance(value, str):
            return value[:10]
        return str(value)

    def _format_wfh_date_text(self, from_date: Any, to_date: Any) -> str:
        normalized_from = self._normalize_date_value(from_date)
        normalized_to = self._normalize_date_value(to_date)
        if not normalized_from or not normalized_to:
            return "N/A"
        try:
            return format_date_range_text(normalized_from, normalized_to)
        except Exception:
            if normalized_from == normalized_to:
                return normalized_from
            return f"{normalized_from} to {normalized_to}"

    def _get_wfh_followups(self, permissions: set[str]) -> List[str]:
        followups: List[str] = []
        if WFH_PERMISSION_NAMES["view_self"] in permissions:
            followups.append("View My WFH")
        if WFH_PERMISSION_NAMES["action_self"] in permissions:
            followups.append("Apply WFH")
        if WFH_PERMISSION_NAMES["view_team"] in permissions:
            followups.append("View Team WFH")
        if WFH_PERMISSION_NAMES["action_approver"] in permissions:
            followups.append("Approve/Reject WFH")
        return followups

    def _match_wfh_action(self, message: str) -> Optional[str]:
        normalized = re.sub(r"\s+", " ", message.strip().lower())
        if not normalized:
            return None
        if looks_like_document_payload(message):
            return None

        direct_map = {
            "apply wfh": "apply",
            "apply for wfh": "apply",
            "apply work from home": "apply",
            "apply for work from home": "apply",
            "view wfh": "view_self",
            "view my wfh": "view_self",
            "view own wfh": "view_self",
            "view wfh record": "view_self",
            "view wfh records": "view_self",
            "view team wfh": "view_team",
            "view wfh approval": "view_team",
            "view wfh approvals": "view_team",
            "approve wfh": "approve",
            "reject wfh": "approve",
            "approve/reject wfh": "approve",
        }
        if normalized in direct_map:
            return direct_map[normalized]

        if "apply" in normalized and is_wfh_intent(normalized):
            return "apply"
        if any(term in normalized for term in ("view", "show", "list")):
            if any(term in normalized for term in ("team", "approval", "approvals")) and is_wfh_intent(normalized):
                return "view_team"
            if is_wfh_intent(normalized):
                return "view_self"
        if any(term in normalized for term in ("approve", "reject")) and (
            is_wfh_intent(normalized) or "approval" in normalized
        ):
            return "approve"
        return None

    def should_handle_wfh_flow(self, conversation_id: str, message: str) -> bool:
        state = self._get_wfh_state(conversation_id)
        if (
            state.get("action")
            or state.get("awaiting_confirmation")
            or state.get("awaiting_approval_reason")
            or state.get("awaiting_day_part")
            or state.get("awaiting_medical")
            or state.get("awaiting_medical_doc")
            or state.get("awaiting_emergency_contact")
        ):
            return True
        if self._match_wfh_action(message):
            return True
        if is_wfh_intent(message):
            return True
        if state.get("context_turns_left", 0) > 0 and not is_leave_intent(message):
            if self._infer_wfh_action_from_context(message):
                return True
        return False

    async def apply_pending_wfh_request(self, conversation_id: str, user_message: str) -> ChatResponse:
        state = self._get_wfh_state(conversation_id)
        from_date = state.get("from_date")
        to_date = state.get("to_date")
        reason = state.get("reason")

        if not from_date or not to_date or not reason:
            self._clear_wfh_state(conversation_id)
            response_text = "I couldn't find a complete WFH request to submit, so I did not apply anything."
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=[],
                follow_up=None,
            )

        apply_args = {
            "from_date": from_date,
            "to_date": to_date,
            "remarks": reason,
            "from_day_part": state.get("from_day_part", 3),
            "to_day_part": state.get("to_day_part", 3),
            "wfh_reason": reason,
            "is_medical": bool(state.get("is_medical")),
            "emergency_contact": state.get("emergency_contact"),
            "wfh_reason_document": state.get("wfh_reason_document"),
        }
        if state.get("number_of_days") is not None:
            apply_args["number_of_days"] = state.get("number_of_days")

        tool_result = await self.agent.invoke_tool("apply_wfh", apply_args)
        tool_call_record = {
            "tool_name": "apply_wfh",
            "parameters": apply_args,
            "result": tool_result,
        }
        self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

        if isinstance(tool_result, dict) and tool_result.get("success") is False:
            response_text = extract_tool_error_message(
                tool_result,
                "I couldn't submit your WFH request. Please check the details and try again.",
            )
            state["awaiting_confirmation"] = False
        else:
            date_text = self._format_wfh_date_text(from_date, to_date)
            response_text = f"Your WFH request for {date_text} has been submitted successfully."
            state["last_wfh_request"] = {
                "from_date": from_date,
                "to_date": to_date,
                "reason": reason,
                "from_day_part": state.get("from_day_part"),
                "to_day_part": state.get("to_day_part"),
                "is_medical": state.get("is_medical"),
                "emergency_contact": state.get("emergency_contact"),
                "number_of_days": state.get("number_of_days"),
            }
            self._clear_wfh_state(conversation_id)

        self.session.add_message(conversation_id, {"role": "user", "content": user_message})
        self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
        self.session.log_conversation_event(
            conversation_id,
            "chat_turn_completed",
            {
                "path": "wfh_apply_submit",
                "user_message": user_message,
                "assistant_response": response_text,
                "tool_calls_made": [tool_call_record],
            },
        )

        return ChatResponse(
            response=response_text,
            conversation_id=conversation_id,
            tool_calls_made=[tool_call_record],
            follow_up=None,
        )

    async def handle_wfh_flow(
        self,
        conversation_id: str,
        user_message: str,
        auth_token: str,
    ) -> Optional[ChatResponse]:
        if not self.should_handle_wfh_flow(conversation_id, user_message):
            return None

        state = self._get_wfh_state(conversation_id)
        tool_calls_made: List[Dict[str, Any]] = []

        permissions = await self.permissions.get_permissions(auth_token, conversation_id)
        followup_actions = self._get_wfh_followups(permissions)
        wfh_permissions_present = sorted(
            [perm for perm in permissions if isinstance(perm, str) and perm.startswith("wfh.")]
        )
        self.session.log_conversation_event(
            conversation_id,
            "wfh_permission_check",
            {
                "total_permissions": len(permissions),
                "wfh_permissions": wfh_permissions_present,
                "required": {
                    "wfh.action.self": WFH_PERMISSION_NAMES["action_self"] in permissions,
                    "wfh.view.self": WFH_PERMISSION_NAMES["view_self"] in permissions,
                    "wfh.view.team": WFH_PERMISSION_NAMES["view_team"] in permissions,
                    "wfh.action.approver": WFH_PERMISSION_NAMES["action_approver"] in permissions,
                },
            },
        )

        if not followup_actions:
            response_text = "You don't have any WFH permissions assigned for your account."
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=[],
                follow_up=None,
            )

        matched_action = self._match_wfh_action(user_message)
        if not matched_action and state.get("context_turns_left", 0) > 0 and not is_leave_intent(user_message):
            inferred_action = self._infer_wfh_action_from_context(user_message)
            if inferred_action:
                matched_action = inferred_action
                self._decrement_wfh_context(conversation_id)
        if matched_action and matched_action != state.get("action"):
            last_request = state.get("last_wfh_request")
            state.clear()
            if last_request:
                state["last_wfh_request"] = last_request
            state["action"] = matched_action
        elif matched_action:
            state["action"] = matched_action

        if not state.get("action"):
            response_text = "What would you like to do with WFH?"
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self._touch_wfh_context(conversation_id)
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=[],
                follow_up=followup_actions,
            )

        action = state.get("action")

        if action == "view_self":
            if WFH_PERMISSION_NAMES["view_self"] not in permissions:
                response_text = "You don't have permission to view your WFH records."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=followup_actions,
                )

            tool_result = await self.agent.invoke_tool("get_wfh_history", {})
            tool_call_record = {
                "tool_name": "get_wfh_history",
                "parameters": {},
                "result": tool_result,
            }
            tool_calls_made.append(tool_call_record)
            self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

            items = extract_list_items(tool_result)
            if not items:
                response_text = "No WFH records were found for the current month."
            else:
                lines = ["Here are your WFH records for the current month:"]
                for idx, item in enumerate(items, start=1):
                    date_text = self._format_wfh_date_text(
                        item.get("fromDate") or item.get("from_date"),
                        item.get("toDate") or item.get("to_date"),
                    )
                    number_of_days = (
                        item.get("numberOfDays")
                        or item.get("noOfDays")
                        or item.get("totalDays")
                        or item.get("days")
                    )
                    status_name = (
                        item.get("statusName")
                        or item.get("status")
                        or item.get("wfhStatusName")
                        or "N/A"
                    )
                    days_text = f"{number_of_days} Day(s)" if number_of_days is not None else "N/A"
                    lines.append(f"{idx}. WFH - {days_text} | {date_text} | {status_name}")
                response_text = "\n".join(lines)

            self._clear_wfh_state(conversation_id)
            self._touch_wfh_context(conversation_id)
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "wfh_view_self",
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
            if WFH_PERMISSION_NAMES["view_team"] not in permissions:
                response_text = "You don't have permission to view team WFH requests."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=followup_actions,
                )

            tool_args = {"status": "Pending"} if "approval" in user_message.lower() else {}
            tool_result = await self.agent.invoke_tool("get_wfh_approvals", tool_args)
            tool_call_record = {
                "tool_name": "get_wfh_approvals",
                "parameters": tool_args,
                "result": tool_result,
            }
            tool_calls_made.append(tool_call_record)
            self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

            if isinstance(tool_result, dict) and tool_result.get("error"):
                response_text = extract_tool_error_message(
                    tool_result,
                    "I couldn't fetch team WFH requests. Please try again.",
                )
                self._clear_wfh_state(conversation_id)
                self._touch_wfh_context(conversation_id)
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                self.session.log_conversation_event(
                    conversation_id,
                    "chat_turn_completed",
                    {
                        "path": "wfh_view_team",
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
                response_text = "No team WFH requests were found for the current month."
            else:
                lines = ["Here are your team WFH requests for the current month:"]
                for idx, item in enumerate(items, start=1):
                    date_text = self._format_wfh_date_text(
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
                    status_name = (
                        item.get("statusName")
                        or item.get("status")
                        or item.get("wfhStatusName")
                        or "N/A"
                    )
                    wfh_id = item.get("wfhTransactionId") or item.get("id")
                    lines.append(f"{idx}. {employee_name} | {date_text} | {status_name} | ID: {wfh_id}")
                response_text = "\n".join(lines)

            next_followups = None
            if WFH_PERMISSION_NAMES["action_approver"] in permissions:
                next_followups = ["Approve/Reject WFH"]

            self._clear_wfh_state(conversation_id)
            self._touch_wfh_context(conversation_id)
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "wfh_view_team",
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
            if WFH_PERMISSION_NAMES["action_approver"] not in permissions:
                response_text = "You don't have permission to approve or reject WFH requests."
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
                    self._clear_wfh_state(conversation_id)
                    response_text = "Okay, I won't process those WFH approvals."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=None,
                    )

                reason_text = user_message.strip().strip(" .")
                pending_ids = state.get("pending_action_ids") or []
                pending_action = state.get("pending_action")
                if not pending_ids or pending_action not in {"approve", "reject"}:
                    self._clear_wfh_state(conversation_id)
                    response_text = "I couldn't find any pending WFH approvals to process."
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
                    "bulk_wfh_action",
                    {"wfh_transaction_ids": pending_ids, "status": status_value},
                )
                tool_call_record = {
                    "tool_name": "bulk_wfh_action",
                    "parameters": {"wfh_transaction_ids": pending_ids, "status": status_value},
                    "result": tool_result,
                }
                tool_calls_made.append(tool_call_record)
                self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

                if isinstance(tool_result, dict) and tool_result.get("error"):
                    response_text = extract_tool_error_message(
                        tool_result,
                        "I couldn't process the WFH approvals. Please try again.",
                    )
                else:
                    action_word = "approved" if status_value == 1 else "rejected"
                    response_text = f"Successfully {action_word} {len(pending_ids)} WFH request(s). Reason noted: {reason_text}"

                self._clear_wfh_state(conversation_id)
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                self.session.log_conversation_event(
                    conversation_id,
                    "chat_turn_completed",
                    {
                        "path": "wfh_approval_submit",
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
                wfh_id = int(match.group(2))
                state["pending_action"] = "approve" if action_word == "approve" else "reject"
                state["pending_action_ids"] = [wfh_id]
                state["awaiting_approval_reason"] = True
                response_text = f"Please provide a reason to {action_word} WFH ID {wfh_id}."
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
                    item.get("wfhTransactionId") or item.get("id")
                    for item in (state.get("pending_approvals") or [])
                    if isinstance(item, dict)
                ]
                pending_ids = [pid for pid in pending_ids if isinstance(pid, int)]
                if not pending_ids:
                    response_text = "I couldn't find any pending WFH approvals to process."
                else:
                    state["pending_action"] = action_word
                    state["pending_action_ids"] = pending_ids
                    state["awaiting_approval_reason"] = True
                    response_text = f"Please provide a reason to {action_word} {len(pending_ids)} WFH request(s)."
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
                    wfh_id = int(id_only_match.group(1))
                    response_text = f"Do you want to approve or reject WFH ID {wfh_id}?"
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=[f"Approve {wfh_id}", f"Reject {wfh_id}"],
                    )

            tool_result = await self.agent.invoke_tool("get_wfh_approvals", {"status": "Pending"})
            tool_call_record = {
                "tool_name": "get_wfh_approvals",
                "parameters": {"status": "Pending"},
                "result": tool_result,
            }
            tool_calls_made.append(tool_call_record)
            self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

            if isinstance(tool_result, dict) and tool_result.get("error"):
                response_text = extract_tool_error_message(
                    tool_result,
                    "I couldn't fetch pending WFH approvals. Please try again.",
                )
                state["pending_approvals"] = []
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                self.session.log_conversation_event(
                    conversation_id,
                    "chat_turn_completed",
                    {
                        "path": "wfh_approval_list",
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
                response_text = "There are no pending WFH requests to approve."
                follow_up = None
            else:
                lines = ["Here are the pending WFH requests:"]
                for idx, item in enumerate(items, start=1):
                    date_text = self._format_wfh_date_text(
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
                    wfh_id = item.get("wfhTransactionId") or item.get("id")
                    lines.append(f"{idx}. {employee_name} | {date_text} | ID: {wfh_id}")
                lines.append("")
                lines.append("Which WFH ID would you like to approve or reject?")
                response_text = "\n".join(lines)

                follow_up = ["Approve All", "Reject All"]
                if len(items) <= 5:
                    for item in items:
                        wfh_id = item.get("wfhTransactionId") or item.get("id")
                        if isinstance(wfh_id, int):
                            follow_up.append(f"Approve {wfh_id}")
                            follow_up.append(f"Reject {wfh_id}")

            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "wfh_approval_list",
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

        if action == "apply":
            if WFH_PERMISSION_NAMES["action_self"] not in permissions:
                response_text = "You don't have permission to apply for WFH."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=followup_actions,
                )

            extracted_from_date, extracted_to_date = self._extract_wfh_dates(user_message, state)
            was_awaiting_day_part = bool(state.get("awaiting_day_part"))
            day_part_info = self._extract_wfh_day_parts(user_message, state)
            skip_reason = bool(
                state.get("awaiting_medical")
                or state.get("awaiting_medical_doc")
                or state.get("awaiting_emergency_contact")
            )
            if day_part_info.get("from_part") is not None:
                state["from_day_part"] = day_part_info["from_part"]
                state["to_day_part"] = day_part_info.get("to_part", day_part_info["from_part"])
                state["pending_half_day"] = False
                state["awaiting_day_part"] = False
                if was_awaiting_day_part:
                    skip_reason = True
            elif day_part_info.get("needs_choice") and was_awaiting_day_part:
                response_text = "Is this WFH for the first half, second half, or full day?"
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=WFH_DAY_PART_FOLLOWUPS,
                )
            elif day_part_info.get("needs_choice"):
                state["pending_half_day"] = True

            extracted_reason = None
            if not skip_reason:
                extracted_reason = self._extract_wfh_reason(
                    user_message,
                    state,
                    allow_plain_text=bool(state.get("from_date") and state.get("to_date")),
                )

            if state.get("awaiting_confirmation"):
                if (
                    extracted_from_date
                    or extracted_reason
                    or day_part_info.get("from_part") is not None
                    or day_part_info.get("needs_choice")
                ):
                    state["awaiting_confirmation"] = False
                elif is_affirmative_response(user_message):
                    return await self.apply_pending_wfh_request(conversation_id, user_message)
                elif is_negative_response(user_message):
                    self._clear_wfh_state(conversation_id)
                    response_text = "I cancelled that WFH request."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=None,
                    )
                else:
                    response_text = "Please confirm whether you want me to submit that WFH request."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=["Yes, Apply", "No, Cancel"],
                    )

            if extracted_from_date and extracted_to_date:
                state["from_date"] = extracted_from_date
                state["to_date"] = extracted_to_date

            if not state.get("from_date") or not state.get("to_date"):
                response_text = (
                    "When would you like to apply for WFH? "
                    "You can pick a quick option below or enter a specific date (e.g., 'March 5 2026') "
                    "or a range (e.g., 'March 5 to March 6 2026'). "
                    "You can also specify 'first half' or 'second half'."
                )
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=WFH_DATE_FOLLOWUPS,
                )

            if state.get("pending_half_day") and not state.get("from_day_part"):
                state["awaiting_day_part"] = True
                date_text = self._format_wfh_date_text(state["from_date"], state["to_date"])
                response_text = (
                    f"For {date_text}, do you want the first half, second half, or full day?"
                )
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=WFH_DAY_PART_FOLLOWUPS,
                )

            if extracted_reason:
                state["reason"] = extracted_reason
                if reason_is_explicitly_medical(extracted_reason):
                    state["is_medical"] = True
                    state["awaiting_medical"] = False

            if state.get("awaiting_medical"):
                if is_affirmative_response(user_message):
                    state["is_medical"] = True
                    state["awaiting_medical"] = False
                elif is_negative_response(user_message):
                    state["is_medical"] = False
                    state["awaiting_medical"] = False
                else:
                    response_text = "Is this a medical WFH request? Please reply Yes or No."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=WFH_MEDICAL_FOLLOWUPS,
                    )

            if state.get("reason") and state.get("is_medical") is None:
                state["awaiting_medical"] = True
                response_text = "Is this a medical WFH request?"
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=WFH_MEDICAL_FOLLOWUPS,
                )

            if state.get("awaiting_medical_doc"):
                document_value, document_error = self._extract_wfh_reason_document(user_message)
                if document_value:
                    state["wfh_reason_document"] = document_value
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
                            "path": "wfh_apply_request_medical_doc",
                            "user_message": user_message,
                            "assistant_response": response_text,
                            "follow_up": follow_up,
                        },
                    )
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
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
                            "path": "wfh_apply_request_medical_doc",
                            "user_message": user_message,
                            "assistant_response": response_text,
                            "follow_up": follow_up,
                        },
                    )
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=follow_up,
                    )

            if state.get("is_medical") is True and not state.get("wfh_reason_document"):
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
                        "path": "wfh_apply_request_medical_doc",
                        "user_message": user_message,
                        "assistant_response": response_text,
                        "follow_up": follow_up,
                    },
                )
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=follow_up,
                )

            if state.get("awaiting_emergency_contact"):
                contact = self._extract_emergency_contact(user_message)
                if contact:
                    state["emergency_contact"] = contact
                    state["awaiting_emergency_contact"] = False
                else:
                    response_text = "Please provide a valid emergency contact number (10-15 digits)."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=None,
                    )

            if state.get("reason") and not state.get("emergency_contact"):
                state["awaiting_emergency_contact"] = True
                response_text = "Please provide an emergency contact number for this WFH request."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=None,
                )

            if not state.get("reason"):
                date_text = self._format_wfh_date_text(state["from_date"], state["to_date"])
                response_text = (
                    f"What is the reason for your WFH on {date_text}? "
                    "You can choose a quick option below or type your own."
                )
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=WFH_REASON_FOLLOWUPS,
                )

            if not state.get("from_day_part"):
                state["from_day_part"] = 3
            if not state.get("to_day_part"):
                state["to_day_part"] = 3

            calc_args = {
                "from_date": state["from_date"],
                "to_date": state["to_date"],
                "from_day_part": state.get("from_day_part", 3),
                "to_day_part": state.get("to_day_part", 3),
            }
            calculation_result = await self.agent.invoke_tool("calculate_wfh_days", calc_args)
            calculation_tool_call = {
                "tool_name": "calculate_wfh_days",
                "parameters": calc_args,
                "result": calculation_result,
            }
            tool_calls_made.append(calculation_tool_call)
            self.session.log_conversation_event(conversation_id, "tool_call", calculation_tool_call)

            if isinstance(calculation_result, dict) and calculation_result.get("error"):
                error_message = extract_tool_error_message(
                    calculation_result,
                    "Please check the dates and try again.",
                )
                response_text = (
                    f"I couldn't calculate WFH days for {self._format_wfh_date_text(state['from_date'], state['to_date'])}. "
                    f"{error_message}"
                )
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=None,
                )

            number_of_days = (
                calculation_result.get("numberOfDays")
                or calculation_result.get("totalDays")
                or calculation_result.get("totalWfhDays")
                or calculation_result.get("totalLeaveDays")
            )
            state["number_of_days"] = number_of_days

            response_lines = [
                "Please confirm your WFH request:",
                f"- **Date**: {self._format_wfh_date_text(state['from_date'], state['to_date'])}",
            ]
            day_part_from = state.get("from_day_part")
            day_part_to = state.get("to_day_part")
            if day_part_from is not None or day_part_to is not None:
                if day_part_from == day_part_to:
                    response_lines.append(
                        f"- **Day Part**: {self._format_wfh_day_part(day_part_from)}"
                    )
                else:
                    response_lines.append(
                        f"- **Day Part**: {self._format_wfh_day_part(day_part_from)} to {self._format_wfh_day_part(day_part_to)}"
                    )
            if state.get("is_medical") is not None:
                response_lines.append(
                    f"- **Medical**: {'Yes' if state.get('is_medical') else 'No'}"
                )
            if state.get("emergency_contact"):
                response_lines.append(
                    f"- **Emergency Contact**: {state.get('emergency_contact')}"
                )
            if state.get("wfh_reason_document"):
                response_lines.append(
                    f"- **Medical Document**: {describe_supporting_document(state.get('wfh_reason_document'))}"
                )
            response_lines.append(f"- **Reason**: {state['reason']}")
            if number_of_days is not None:
                response_lines.append(f"- **Days**: {number_of_days}")
            response_lines.append("")
            response_lines.append("Would you like to proceed with this WFH request?")
            response_text = "\n".join(response_lines)

            state["awaiting_confirmation"] = True
            state["last_wfh_request"] = {
                "from_date": state.get("from_date"),
                "to_date": state.get("to_date"),
                "reason": state.get("reason"),
                "from_day_part": state.get("from_day_part"),
                "to_day_part": state.get("to_day_part"),
                "is_medical": state.get("is_medical"),
                "emergency_contact": state.get("emergency_contact"),
                "number_of_days": number_of_days,
            }

            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "wfh_apply_confirm",
                    "user_message": user_message,
                    "assistant_response": response_text,
                    "tool_calls_made": tool_calls_made,
                },
            )
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=["Yes, Apply", "No, Cancel"],
            )

        return None
