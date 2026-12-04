import logging
import traceback
from datetime import datetime
from typing import Any, Dict, List

from fastapi import HTTPException
from langchain_core.messages import SystemMessage

from models.chat import ChatResponse
from services.agent_service import AgentService
from services.conversation_store import SessionStore
from services.leave_service import LeaveService
from services.permissions_service import PermissionsService
from services.regularization_service import RegularizationService
from services.utils import (
    extract_message_content,
    extract_tool_interactions,
    parse_follow_ups,
    serialize_messages,
)
from services.wfh_service import WfhService

logger = logging.getLogger(__name__)


class ChatOrchestrator:
    """Composition root for the chat pipeline: owns the session store, the
    Azure/MCP agent, the shared permissions cache, and the three domain flow
    services, and replicates the original `ChatService.process_chat` dispatch
    order (leave/WFH swap only when one is mid medical-document upload,
    otherwise WFH -> leave -> regularization -> generic LLM agent fallback)."""

    def __init__(self):
        self.session = SessionStore()
        self.agent = AgentService()
        self.permissions = PermissionsService(self.agent, self.session)
        self.leave = LeaveService(self.session, self.agent, self.permissions)
        self.wfh = WfhService(self.session, self.agent, self.permissions)
        self.regularization = RegularizationService(self.session, self.agent, self.permissions)

    async def initialize_azure_client(self):
        await self.agent.initialize_azure_client()

    async def initialize_with_token(self, auth_token: str):
        await self.agent.initialize_with_token(auth_token)

    async def process_chat(self, message: str, conversation_id: str, auth_token: str) -> ChatResponse:
        """Process chat message - let LLM handle everything"""

        if not auth_token:
            raise HTTPException(status_code=401, detail="Authorization token is required")

        await self.initialize_with_token(auth_token)

        try:
            self.session.restore_persisted_conversation_snapshot(conversation_id)
            pending_leave_state = self.session.leave_application_states.get(conversation_id, {})
            pending_wfh_state = self.session.wfh_states.get(conversation_id, {})
            awaiting_confirmation = bool(pending_leave_state.get("awaiting_confirmation"))
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_started",
                {
                    "user_message": message,
                    "awaiting_leave_confirmation": awaiting_confirmation,
                    "pending_leave_state": pending_leave_state,
                    "history_length": len(self.session.get_conversation(conversation_id)),
                },
            )

            if pending_leave_state.get("awaiting_medical_doc") and not pending_wfh_state.get("awaiting_medical_doc"):
                leave_flow_response = await self.leave.handle_leave_flow(conversation_id, message, auth_token)
                if leave_flow_response is not None:
                    return leave_flow_response

                wfh_flow_response = await self.wfh.handle_wfh_flow(conversation_id, message, auth_token)
                if wfh_flow_response is not None:
                    return wfh_flow_response
            elif pending_wfh_state.get("awaiting_medical_doc") and not pending_leave_state.get("awaiting_medical_doc"):
                wfh_flow_response = await self.wfh.handle_wfh_flow(conversation_id, message, auth_token)
                if wfh_flow_response is not None:
                    return wfh_flow_response

                leave_flow_response = await self.leave.handle_leave_flow(conversation_id, message, auth_token)
                if leave_flow_response is not None:
                    return leave_flow_response
            else:
                wfh_flow_response = await self.wfh.handle_wfh_flow(conversation_id, message, auth_token)
                if wfh_flow_response is not None:
                    return wfh_flow_response

                leave_flow_response = await self.leave.handle_leave_flow(conversation_id, message, auth_token)
                if leave_flow_response is not None:
                    return leave_flow_response

            regularization_flow_response = await self.regularization.handle_regularization_flow(
                conversation_id, message, auth_token
            )
            if regularization_flow_response is not None:
                return regularization_flow_response

            # Get conversation history
            conversation_history = self.session.get_conversation(conversation_id)

            # Build messages with system prompt
            messages = []

            # Add system message with current date
            current_date = datetime.now().strftime("%Y-%m-%d (%A, %B %d, %Y)")
            system_message = self.agent.system_prompt.format(current_date=current_date)
            messages.append(SystemMessage(content=system_message))

            # Add conversation history
            for msg in conversation_history:
                messages.append(msg)

            # Add current user message
            messages.append({"role": "user", "content": message})
            self.session.log_conversation_event(
                conversation_id,
                "agent_input",
                {
                    "messages": serialize_messages(messages),
                },
            )

            logger.info(f" User message: {message}")
            logger.info(f" Conversation history length: {len(conversation_history)}")

            # Let the agent handle everything
            response = await self.agent.agent.ainvoke({"messages": messages})

            # Extract assistant's response
            assistant_message = extract_message_content(response['messages'][-1].content)
            if not isinstance(assistant_message, str):
                assistant_message = str(assistant_message)

            logger.info(f" Assistant raw response: {assistant_message}")

            # Parse follow-ups from response
            clean_response, follow_ups = parse_follow_ups(assistant_message)
            serialized_response_messages = serialize_messages(response.get("messages", []))
            tool_interactions = extract_tool_interactions(response.get("messages", []))

            self.leave.capture_leave_type_mappings(conversation_id, response.get("messages", []))
            pending_confirmation = self.leave.extract_pending_leave_confirmation(clean_response)
            if pending_confirmation:
                state = self.session.leave_application_states.setdefault(conversation_id, {})
                state.update(pending_confirmation)
                self.session.log_conversation_event(
                    conversation_id,
                    "pending_leave_confirmation",
                    pending_confirmation,
                )
            elif awaiting_confirmation:
                self.leave.clear_leave_application_state(conversation_id)

            logger.info(f" Clean response: {clean_response}")
            logger.info(f" Follow-ups: {follow_ups}")
            self.session.log_conversation_event(
                conversation_id,
                "agent_output",
                {
                    "raw_assistant_response": assistant_message,
                    "clean_response": clean_response,
                    "follow_ups": follow_ups,
                    "response_messages": serialized_response_messages,
                    "tool_interactions": tool_interactions,
                },
            )

            # Save to conversation history (save clean response without follow-up markers)
            self.session.add_message(conversation_id, {"role": "user", "content": message})
            self.session.add_message(conversation_id, {"role": "assistant", "content": clean_response})

            # Extract tool calls made
            tool_calls_made = []
            for msg in response['messages']:
                if hasattr(msg, 'tool_calls') and msg.tool_calls:
                    for tool_call in msg.tool_calls:
                        tool_calls_made.append({
                            "tool_name": tool_call.get('name', 'unknown'),
                            "parameters": tool_call.get('args', {}),
                            "result": "executed"
                        })
                        logger.info(f"Tool called: {tool_call.get('name')} with args: {tool_call.get('args')}")

            if tool_calls_made:
                self.session.log_conversation_event(
                    conversation_id,
                    "tool_calls",
                    {"tool_calls": tool_calls_made},
                )

            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_completed",
                {
                    "path": "agent",
                    "user_message": message,
                    "assistant_response": clean_response,
                    "follow_up": follow_ups,
                    "tool_calls_made": tool_calls_made,
                },
            )

            return ChatResponse(
                response=clean_response,
                conversation_id=conversation_id,
                tool_calls_made=tool_calls_made,
                follow_up=follow_ups
            )

        except Exception as e:
            logger.error(f" Error processing chat: {e}")
            logger.error(traceback.format_exc())
            error_response = f"I apologize, but I encountered an error: {str(e)}"
            self.session.log_conversation_event(
                conversation_id,
                "chat_turn_error",
                {
                    "user_message": message,
                    "error": str(e),
                    "traceback": traceback.format_exc(),
                    "assistant_response": error_response,
                },
            )
            return ChatResponse(
                response=error_response,
                conversation_id=conversation_id,
                tool_calls_made=[],
                follow_up=None
            )

    async def cleanup(self):
        """Clean up resources"""
        await self.agent.cleanup()
