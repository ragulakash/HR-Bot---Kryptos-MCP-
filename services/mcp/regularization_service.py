import re
from typing import Any, Dict, List, Optional

from config import REGULARIZATION_CONTEXT_TURNS, REGULARIZATION_PERMISSION_NAMES
from models.chat import ChatResponse
from services.utils import (
    extract_dates_from_message,
    extract_tool_error_message,
    is_leave_intent,
    is_negative_response,
    is_regularization_intent,
    is_wfh_intent,
)


def get_regularization_state(session_store, conversation_id: str) -> Dict[str, Any]:
    return session_store.regularization_states.setdefault(conversation_id, {})


def touch_regularization_context(session_store, conversation_id: str, turns: int = REGULARIZATION_CONTEXT_TURNS):
    state = get_regularization_state(session_store, conversation_id)
    current = state.get("context_turns_left", 0)
    state["context_turns_left"] = max(current, turns)
    session_store.persist_conversation_snapshot(conversation_id)


def decrement_regularization_context(session_store, conversation_id: str):
    state = get_regularization_state(session_store, conversation_id)
    remaining = state.get("context_turns_left", 0)
    if remaining > 0:
        state["context_turns_left"] = remaining - 1
        session_store.persist_conversation_snapshot(conversation_id)


class RegularizationService:
    """Handles the attendance-regularization conversational flow (view own /
    view team / approve / apply), mirroring the leave and WFH flows."""

    def __init__(self, session_store, agent_service, permissions_service):
        self.session = session_store
        self.agent = agent_service
        self.permissions = permissions_service

    def _get_regularization_state(self, conversation_id: str) -> Dict[str, Any]:
        return get_regularization_state(self.session, conversation_id)

    def _touch_regularization_context(self, conversation_id: str):
        touch_regularization_context(self.session, conversation_id)

    def _decrement_regularization_context(self, conversation_id: str):
        decrement_regularization_context(self.session, conversation_id)

    def _infer_regularization_action_from_context(self, message: str) -> Optional[str]:
        normalized = re.sub(r"\s+", " ", message.strip().lower())
        if not normalized:
            return None
        if is_wfh_intent(normalized) or is_leave_intent(normalized):
            return None
        if any(term in normalized for term in ("apply", "regularize", "regularise", "request", "submit")):
            return "apply"
        if any(term in normalized for term in ("approve", "reject", "approval", "approvals")):
            return "approve"
        if "team" in normalized:
            return "view_team"
        if any(term in normalized for term in ("view", "history", "show", "list", "record")):
            return "view_self"
        return None

    def _match_regularization_action(self, message: str) -> Optional[str]:
        normalized = re.sub(r"\s+", " ", message.strip().lower())
        if not normalized:
            return None

        direct_map = {
            "apply regularization": "apply",
            "apply for regularization": "apply",
            "regularize attendance": "apply",
            "regularisation": "view_self",
            "regularization": "view_self",
            "view regularization": "view_self",
            "view my regularization": "view_self",
            "my regularization": "view_self",
            "regularization history": "view_self",
            "view team regularization": "view_team",
            "team regularization": "view_team",
            "team regularizations": "view_team",
            "regularization approvals": "approve",
            "approve regularization": "approve",
            "reject regularization": "approve",
            "approve/reject regularization": "approve",
        }
        if normalized in direct_map:
            return direct_map[normalized]

        if any(term in normalized for term in ("apply", "regularize", "regularise")) and (
            "regular" in normalized or "attendance" in normalized
        ):
            return "apply"
        if any(term in normalized for term in ("approve", "reject")) and "regular" in normalized:
            return "approve"
        if any(term in normalized for term in ("view", "show", "list", "history", "record")) and (
            "regular" in normalized or "attendance" in normalized
        ):
            if "team" in normalized:
                return "view_team"
            return "view_self"
        if is_regularization_intent(normalized):
            return None
        return None

    def _get_regularization_followups(self, permissions: set[str]) -> List[str]:
        followups: List[str] = []
        if (
            REGULARIZATION_PERMISSION_NAMES["view_own"] in permissions
            or REGULARIZATION_PERMISSION_NAMES["apply"] in permissions
        ):
            followups.append("View My Regularizations")
        if REGULARIZATION_PERMISSION_NAMES["apply"] in permissions:
            followups.append("Apply Regularization")
        if (
            REGULARIZATION_PERMISSION_NAMES["view_team"] in permissions
            or REGULARIZATION_PERMISSION_NAMES["review"] in permissions
        ):
            followups.append("View Team Regularizations")
        if REGULARIZATION_PERMISSION_NAMES["review"] in permissions:
            followups.append("Approve/Reject Regularizations")
        return followups

    def should_handle_regularization_flow(self, conversation_id: str, message: str) -> bool:
        if not message or not isinstance(message, str):
            return False

        state = self._get_regularization_state(conversation_id)
        normalized_message = re.sub(r"\s+", " ", message.strip().lower())
        non_regularization_context_switches = (
            "leave",
            "wfh",
            "work from home",
        )
        if (
            not state.get("action")
            and not state.get("awaiting_approval_reason")
            and not state.get("awaiting_apply_remarks")
            and any(term in normalized_message for term in non_regularization_context_switches)
        ):
            return False
        if state.get("action") or state.get("awaiting_approval_reason") or state.get("awaiting_apply_remarks"):
            return True
        if any(
            state.get(key)
            for key in (
                "pending_approvals",
                "pending_attendances",
                "apply_attendance_id",
                "apply_regularization_type_id",
            )
        ):
            return True
        if self._match_regularization_action(message):
            return True
        if is_regularization_intent(message):
            return True
        if state.get("context_turns_left", 0) > 0 and not is_wfh_intent(message) and not is_leave_intent(message):
            if self._infer_regularization_action_from_context(message):
                return True
        return False

    async def handle_regularization_flow(
        self,
        conversation_id: str,
        user_message: str,
        auth_token: str,
    ) -> Optional[ChatResponse]:
        if not self.should_handle_regularization_flow(conversation_id, user_message):
            return None

        state = self._get_regularization_state(conversation_id)
        tool_calls_made: List[Dict[str, Any]] = []

        permissions = await self.permissions.get_permissions(auth_token, conversation_id)
        followup_actions = self._get_regularization_followups(permissions)
        regularization_permissions_present = sorted(
            [perm for perm in permissions if isinstance(perm, str) and perm.startswith("attendance.regularization.")]
        )
        self.session.log_conversation_event(
            conversation_id,
            "regularization_permission_check",
            {
                "total_permissions": len(permissions),
                "regularization_permissions": regularization_permissions_present,
                "required": {
                    "attendance.regularization.view.own": REGULARIZATION_PERMISSION_NAMES["view_own"] in permissions,
                    "attendance.regularization.apply": REGULARIZATION_PERMISSION_NAMES["apply"] in permissions,
                    "attendance.regularization.view.team": REGULARIZATION_PERMISSION_NAMES["view_team"] in permissions,
                    "attendance.regularization.review": REGULARIZATION_PERMISSION_NAMES["review"] in permissions,
                },
            },
        )

        if not followup_actions:
            response_text = "You don't have any regularization permissions assigned for your account."
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=[],
                follow_up=None,
            )

        matched_action = self._match_regularization_action(user_message)
        if not matched_action and state.get("context_turns_left", 0) > 0:
            inferred_action = self._infer_regularization_action_from_context(user_message)
            if inferred_action:
                matched_action = inferred_action
                self._decrement_regularization_context(conversation_id)

        if matched_action and matched_action != state.get("action"):
            state.clear()
            state["action"] = matched_action
        elif matched_action:
            state["action"] = matched_action

        has_apply_state = any(
            state.get(key)
            for key in (
                "apply_attendance_id",
                "apply_regularization_type_id",
                "awaiting_apply_remarks",
            )
        )
        if not state.get("action") and not has_apply_state:
            response_text = "What would you like to do about your regularization?"
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            self._touch_regularization_context(conversation_id)
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=[],
                follow_up=followup_actions,
            )

        action = state.get("action")
        normalized_message = re.sub(r"\s+", " ", user_message.strip().lower())

        def extract_items(payload: Any) -> List[Dict[str, Any]]:
            if isinstance(payload, dict):
                items = payload.get("items") or payload.get("data") or payload.get("result") or []
                return [item for item in items if isinstance(item, dict)]
            if isinstance(payload, list):
                return [item for item in payload if isinstance(item, dict)]
            return []

        if action == "view_self":
            if (
                REGULARIZATION_PERMISSION_NAMES["view_own"] not in permissions
                and REGULARIZATION_PERMISSION_NAMES["apply"] not in permissions
            ):
                response_text = "You don't have permission to view your regularization records."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=followup_actions,
                )

            tool_args = {"status": "Pending", "page_size": 100}
            tool_result = await self.agent.invoke_tool("get_pending_attendances", tool_args)
            tool_call_record = {
                "tool_name": "get_pending_attendances",
                "parameters": tool_args,
                "result": tool_result,
            }
            tool_calls_made.append(tool_call_record)
            self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

            if isinstance(tool_result, dict) and tool_result.get("error"):
                response_text = extract_tool_error_message(
                    tool_result,
                    "I couldn't fetch your regularization records. Please try again.",
                )
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=None,
                )

            items = extract_items(tool_result)
            if not items:
                response_text = "No pending attendance records were found for regularization."
            else:
                lines = ["Here are your pending attendance records:"]
                for idx, item in enumerate(items, start=1):
                    date_text = (
                        item.get("attendanceDate")
                        or item.get("date")
                        or item.get("attendance_date")
                        or "N/A"
                    )
                    attendance_type = (
                        item.get("attendanceType")
                        or item.get("attendanceTypeName")
                        or item.get("type")
                        or "Attendance"
                    )
                    status_name = item.get("status") or item.get("statusName") or "PENDING"
                    lines.append(f"{idx}. {date_text} | {attendance_type} | {status_name}")
                response_text = "\n".join(lines)

            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=None,
            )

        if action == "view_team":
            if (
                REGULARIZATION_PERMISSION_NAMES["view_team"] not in permissions
                and REGULARIZATION_PERMISSION_NAMES["review"] not in permissions
            ):
                response_text = "You don't have permission to view team regularizations."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=followup_actions,
                )

            tool_args = {"status": "Pending", "page_size": 100}
            tool_result = await self.agent.invoke_tool("get_regularizations", tool_args)
            tool_call_record = {
                "tool_name": "get_regularizations",
                "parameters": tool_args,
                "result": tool_result,
            }
            tool_calls_made.append(tool_call_record)
            self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

            if isinstance(tool_result, dict) and tool_result.get("error"):
                response_text = extract_tool_error_message(
                    tool_result,
                    "I couldn't fetch team regularizations. Please try again.",
                )
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=None,
                )

            items = extract_items(tool_result)
            if not items:
                response_text = "No team regularization requests were found."
            else:
                lines = ["Here are the pending regularizations from your team:"]
                for idx, item in enumerate(items, start=1):
                    employee_name = (
                        item.get("employeeName")
                        or item.get("employeeFullName")
                        or item.get("empName")
                        or item.get("userName")
                        or "Employee"
                    )
                    reg_type = (
                        item.get("regularizationTypeName")
                        or item.get("regularizationType")
                        or item.get("type")
                        or "Regularization"
                    )
                    date_text = (
                        item.get("attendanceDate")
                        or item.get("date")
                        or item.get("regularizationDate")
                        or "N/A"
                    )
                    lines.append(f"{idx}. {employee_name} | {reg_type} | {date_text}")
                response_text = "\n".join(lines)

            next_followups = None
            if REGULARIZATION_PERMISSION_NAMES["review"] in permissions:
                next_followups = ["Approve/Reject Regularizations"]

            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=next_followups,
            )

        if action == "approve":
            if REGULARIZATION_PERMISSION_NAMES["review"] not in permissions:
                response_text = "You don't have permission to approve or reject regularizations."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=followup_actions,
                )

            if state.get("awaiting_approval_reason"):
                if is_negative_response(normalized_message):
                    state.clear()
                    response_text = "Okay, I won't process those regularization approvals."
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
                    state.clear()
                    response_text = "I couldn't find any pending regularizations to process."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=None,
                    )

                approve_flag = pending_action == "approve"
                comments = reason_text or ("Approved via Assistant" if approve_flag else "Rejected via Assistant")
                tool_result = await self.agent.invoke_tool(
                    "approve_regularizations",
                    {
                        "regularization_ids": pending_ids,
                        "approve": approve_flag,
                        "reviewer_comments": comments,
                    },
                )
                tool_call_record = {
                    "tool_name": "approve_regularizations",
                    "parameters": {
                        "regularization_ids": pending_ids,
                        "approve": approve_flag,
                        "reviewer_comments": comments,
                    },
                    "result": tool_result,
                }
                tool_calls_made.append(tool_call_record)
                self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

                if isinstance(tool_result, dict) and tool_result.get("error"):
                    response_text = extract_tool_error_message(
                        tool_result,
                        "I couldn't process the regularizations. Please try again.",
                    )
                else:
                    action_word = "approved" if approve_flag else "rejected"
                    response_text = f"Successfully {action_word} {len(pending_ids)} regularization(s)."
                    if reason_text:
                        response_text += f" Reason noted: {reason_text}"

                state.clear()
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=None,
                )

            match = re.search(r"\b(approve|reject)\s+#?(\d+)\b", normalized_message)
            if match and state.get("pending_approvals"):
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
                reg_id = target.get("id") or target.get("regularizationId")
                if not isinstance(reg_id, int):
                    response_text = f"I couldn't find a valid regularization for SNo {sno}."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=None,
                    )

                state["pending_action"] = "approve" if action_word == "approve" else "reject"
                state["pending_action_ids"] = [reg_id]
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
                pending_items = state.get("pending_approvals") or []
                pending_ids = [
                    item.get("id") or item.get("regularizationId")
                    for item in pending_items
                    if isinstance(item, dict)
                ]
                pending_ids = [pid for pid in pending_ids if isinstance(pid, int)]
                if not pending_ids:
                    response_text = "I couldn't find any pending regularizations to process."
                else:
                    state["pending_action"] = action_word
                    state["pending_action_ids"] = pending_ids
                    state["awaiting_approval_reason"] = True
                    response_text = (
                        f"Please provide a reason (optional) to {action_word} {len(pending_ids)} regularization(s). "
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

            tool_args = {"status": "Pending", "page_size": 100}
            tool_result = await self.agent.invoke_tool("get_regularizations", tool_args)
            tool_call_record = {
                "tool_name": "get_regularizations",
                "parameters": tool_args,
                "result": tool_result,
            }
            tool_calls_made.append(tool_call_record)
            self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

            if isinstance(tool_result, dict) and tool_result.get("error"):
                response_text = extract_tool_error_message(
                    tool_result,
                    "I couldn't fetch pending regularizations. Please try again.",
                )
                state["pending_approvals"] = []
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=tool_calls_made,
                    follow_up=None,
                )

            items = extract_items(tool_result)
            state["pending_approvals"] = items
            if not items:
                response_text = "There are no pending regularizations to approve."
                follow_up = None
            else:
                lines = ["Here are the pending regularizations from your team:"]
                for idx, item in enumerate(items, start=1):
                    employee_name = (
                        item.get("employeeName")
                        or item.get("employeeFullName")
                        or item.get("empName")
                        or item.get("userName")
                        or "Employee"
                    )
                    reg_type = (
                        item.get("regularizationTypeName")
                        or item.get("regularizationType")
                        or item.get("type")
                        or "Regularization"
                    )
                    date_text = (
                        item.get("attendanceDate")
                        or item.get("date")
                        or item.get("regularizationDate")
                        or "N/A"
                    )
                    lines.append(f"{idx}. {employee_name} | {reg_type} | {date_text}")
                lines.append("")
                lines.append("Which SNo would you like to approve or reject?")
                response_text = "\n".join(lines)

                follow_up = ["Approve All", "Reject All"]
                for idx in range(1, len(items) + 1):
                    follow_up.append(f"Approve {idx}")
                    follow_up.append(f"Reject {idx}")

            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=follow_up,
            )

        if action == "apply":
            if REGULARIZATION_PERMISSION_NAMES["apply"] not in permissions:
                response_text = "You don't have permission to apply for regularization."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=followup_actions,
                )

            # Step 1: pick attendance record
            if not state.get("apply_attendance_id"):
                pending_items = state.get("pending_attendances") or []
                sno_match = re.search(r"\b(\d+)\b", normalized_message)
                if sno_match and pending_items:
                    sno = int(sno_match.group(1))
                    if 1 <= sno <= len(pending_items):
                        target = pending_items[sno - 1]
                        attendance_id = (
                            target.get("attendanceId")
                            or target.get("attendance_id")
                            or target.get("id")
                        )
                        attendance_date = (
                            target.get("attendanceDate")
                            or target.get("date")
                            or target.get("attendance_date")
                        )
                        if not isinstance(attendance_id, int):
                            response_text = f"I couldn't find a valid attendance record for SNo {sno}."
                            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                            return ChatResponse(
                                response=response_text,
                                conversation_id=conversation_id,
                                tool_calls_made=[],
                                follow_up=None,
                            )
                        state["apply_attendance_id"] = attendance_id
                        state["apply_attendance_date"] = attendance_date
                    else:
                        response_text = f"SNo {sno} is out of range. Please choose a valid SNo."
                        self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                        self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                        return ChatResponse(
                            response=response_text,
                            conversation_id=conversation_id,
                            tool_calls_made=[],
                            follow_up=None,
                        )
                if not state.get("apply_attendance_id"):
                    tool_args = {"status": "Pending", "page_size": 100}
                    tool_result = await self.agent.invoke_tool("get_pending_attendances", tool_args)
                    tool_call_record = {
                        "tool_name": "get_pending_attendances",
                        "parameters": tool_args,
                        "result": tool_result,
                    }
                    tool_calls_made.append(tool_call_record)
                    self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

                    if isinstance(tool_result, dict) and tool_result.get("error"):
                        response_text = extract_tool_error_message(
                            tool_result,
                            "I couldn't fetch your pending attendance records. Please try again.",
                        )
                        self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                        self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                        return ChatResponse(
                            response=response_text,
                            conversation_id=conversation_id,
                            tool_calls_made=tool_calls_made,
                            follow_up=None,
                        )

                    pending_items = extract_items(tool_result)
                    state["pending_attendances"] = pending_items
                    if not pending_items:
                        response_text = "You don't have any pending attendance records to regularize."
                        self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                        self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                        return ChatResponse(
                            response=response_text,
                            conversation_id=conversation_id,
                            tool_calls_made=tool_calls_made,
                            follow_up=None,
                        )

                    lines = ["Select the attendance record you want to regularize:"]
                    for idx, item in enumerate(pending_items, start=1):
                        date_text = (
                            item.get("attendanceDate")
                            or item.get("date")
                            or item.get("attendance_date")
                            or "N/A"
                        )
                        attendance_type = (
                            item.get("attendanceType")
                            or item.get("attendanceTypeName")
                            or item.get("type")
                            or "Attendance"
                        )
                        status_name = item.get("status") or item.get("statusName") or "PENDING"
                        lines.append(f"{idx}. {date_text} | {attendance_type} | {status_name}")
                    response_text = "\n".join(lines)
                    follow_up = []
                    for idx in range(1, len(pending_items) + 1):
                        follow_up.append(str(idx))

                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=tool_calls_made,
                        follow_up=follow_up,
                    )

            # Step 2: pick regularization type
            if not state.get("apply_regularization_type_id"):
                type_map = state.get("regularization_type_map") or {}
                if not type_map:
                    tool_result = await self.agent.invoke_tool(
                        "get_regularization_types",
                        {"is_active": True, "page_size": 100},
                    )
                    tool_call_record = {
                        "tool_name": "get_regularization_types",
                        "parameters": {"is_active": True, "page_size": 100},
                        "result": tool_result,
                    }
                    tool_calls_made.append(tool_call_record)
                    self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

                    if isinstance(tool_result, dict) and tool_result.get("error"):
                        response_text = extract_tool_error_message(
                            tool_result,
                            "I couldn't fetch regularization types. Please try again.",
                        )
                        self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                        self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                        return ChatResponse(
                            response=response_text,
                            conversation_id=conversation_id,
                            tool_calls_made=tool_calls_made,
                            follow_up=None,
                        )

                    type_items = extract_items(tool_result)
                    type_map = {}
                    for item in type_items:
                        name = (
                            item.get("regularizationTypeName")
                            or item.get("name")
                            or item.get("regularizationType")
                        )
                        type_id = item.get("regularizationTypeId") or item.get("id")
                        if isinstance(name, str) and isinstance(type_id, int):
                            type_map[re.sub(r"\s+", " ", name.strip().lower())] = {
                                "id": type_id,
                                "name": name.strip(),
                            }
                    state["regularization_type_map"] = type_map

                normalized_choice = re.sub(r"\s+", " ", user_message.strip().lower())
                if normalized_choice in type_map:
                    selection = type_map[normalized_choice]
                    state["apply_regularization_type_id"] = selection["id"]
                    state["apply_regularization_type_name"] = selection["name"]
                else:
                    if type_map:
                        response_text = "Which regularization type would you like to apply?"
                        follow_up = [entry["name"] for entry in type_map.values()]
                    else:
                        response_text = "No regularization types were found for your account."
                        follow_up = None

                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=tool_calls_made,
                        follow_up=follow_up,
                    )

            # Step 3: remarks
            if "apply_remarks" not in state:
                if state.get("awaiting_apply_remarks"):
                    remarks = user_message.strip()
                    if normalized_message in {"skip", "no", "none", "no reason", "n/a", "na"}:
                        remarks = ""
                    elif not remarks:
                        response_text = "Please provide a reason for the regularization, or say 'skip'."
                        self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                        self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                        return ChatResponse(
                            response=response_text,
                            conversation_id=conversation_id,
                            tool_calls_made=[],
                            follow_up=None,
                        )
                    state["apply_remarks"] = remarks
                    state["awaiting_apply_remarks"] = False
                else:
                    state["awaiting_apply_remarks"] = True
                    response_text = "Please provide a reason for the regularization, or say 'skip'."
                    self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                    self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                    return ChatResponse(
                        response=response_text,
                        conversation_id=conversation_id,
                        tool_calls_made=[],
                        follow_up=None,
                    )

            # Submit regularization
            attendance_id = state.get("apply_attendance_id")
            attendance_date = state.get("apply_attendance_date")
            reg_type_id = state.get("apply_regularization_type_id")
            remarks = state.get("apply_remarks", "")

            if not attendance_date:
                leave_state = self.session.leave_application_states.setdefault(conversation_id, {})
                extracted_from_date, _ = extract_dates_from_message(user_message, leave_state)
                attendance_date = extracted_from_date

            if not attendance_date:
                response_text = "Please provide the attendance date (YYYY-MM-DD)."
                self.session.add_message(conversation_id, {"role": "user", "content": user_message})
                self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
                return ChatResponse(
                    response=response_text,
                    conversation_id=conversation_id,
                    tool_calls_made=[],
                    follow_up=None,
                )

            tool_result = await self.agent.invoke_tool(
                "apply_regularization",
                {
                    "attendance_id": attendance_id,
                    "regularization_type_id": reg_type_id,
                    "attendance_date": attendance_date,
                    "remarks": remarks,
                },
            )
            tool_call_record = {
                "tool_name": "apply_regularization",
                "parameters": {
                    "attendance_id": attendance_id,
                    "regularization_type_id": reg_type_id,
                    "attendance_date": attendance_date,
                    "remarks": remarks,
                },
                "result": tool_result,
            }
            tool_calls_made.append(tool_call_record)
            self.session.log_conversation_event(conversation_id, "tool_call", tool_call_record)

            if isinstance(tool_result, dict) and tool_result.get("error"):
                response_text = extract_tool_error_message(
                    tool_result,
                    "I couldn't submit the regularization request. Please try again.",
                )
            else:
                response_text = "Your regularization request has been submitted."

            state.clear()
            self.session.add_message(conversation_id, {"role": "user", "content": user_message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": response_text})
            return ChatResponse(
                response=response_text,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=None,
            )

        return None
