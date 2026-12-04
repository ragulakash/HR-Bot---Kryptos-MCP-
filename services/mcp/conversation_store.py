import json
import logging
import os
import re
from datetime import datetime
from typing import Any, Dict, List

from config import CONVERSATION_LOG_DIR

logger = logging.getLogger(__name__)


class SessionStore:
    """Owns conversation history, the per-domain flow state dicts (leave/WFH/
    regularization), and their on-disk persistence + JSONL event logging.

    Kept as a single collaborator (rather than one store per domain) because a
    single conversation snapshot file bundles all three domains' state
    together - the original monolith always persisted/restored them as one
    unit, and splitting that would require awkward cross-service wiring for no
    behavioral benefit.
    """

    def __init__(self):
        self.conversations: Dict[str, List[Dict[str, Any]]] = {}
        self.leave_application_states: Dict[str, Dict[str, Any]] = {}
        self.wfh_states: Dict[str, Dict[str, Any]] = {}
        self.regularization_states: Dict[str, Dict[str, Any]] = {}

        self.enable_conversation_file_logging = os.getenv(
            "ENABLE_CONVERSATION_FILE_LOGGING",
            "true"
        ).strip().lower() in {"1", "true", "yes", "on"}
        if self.enable_conversation_file_logging:
            os.makedirs(CONVERSATION_LOG_DIR, exist_ok=True)

    def get_conversation(self, conversation_id: str) -> List[Dict[str, Any]]:
        if conversation_id not in self.conversations:
            self.restore_persisted_conversation_snapshot(conversation_id)
        return self.conversations.get(conversation_id, [])

    def get_conversation_records(self, conversation_id: str) -> List[Dict[str, Any]]:
        if not self.enable_conversation_file_logging:
            return []
        path = self._conversation_log_path(conversation_id)
        if not os.path.exists(path):
            return []
        records: List[Dict[str, Any]] = []
        try:
            with open(path, "r", encoding="utf-8") as log_file:
                for line in log_file:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        records.append(json.loads(line))
                    except Exception:
                        records.append({"raw": line})
        except Exception as exc:
            logger.warning("Failed to read conversation log for %s: %s", conversation_id, exc)
        return records

    def add_message(self, conversation_id: str, message: Dict[str, Any]):
        if conversation_id not in self.conversations:
            self.conversations[conversation_id] = []
        self.conversations[conversation_id].append(message)
        self.log_conversation_event(
            conversation_id,
            "message",
            {
                "role": message.get("role"),
                "content": message.get("content"),
            },
        )
        self.persist_conversation_snapshot(conversation_id)

    def _sanitize_conversation_id(self, conversation_id: str) -> str:
        sanitized = re.sub(r"[^A-Za-z0-9_.-]", "_", conversation_id)
        return sanitized or "conversation"

    def _conversation_log_path(self, conversation_id: str) -> str:
        filename = f"{self._sanitize_conversation_id(conversation_id)}.jsonl"
        return os.path.join(CONVERSATION_LOG_DIR, filename)

    def _conversation_state_path(self, conversation_id: str) -> str:
        filename = f"{self._sanitize_conversation_id(conversation_id)}.state"
        return os.path.join(CONVERSATION_LOG_DIR, filename)

    def persist_conversation_snapshot(self, conversation_id: str):
        if not self.enable_conversation_file_logging:
            return

        snapshot = {
            "conversation_id": conversation_id,
            "messages": self.conversations.get(conversation_id, []),
            "leave_state": self.leave_application_states.get(conversation_id, {}),
            "wfh_state": self.wfh_states.get(conversation_id, {}),
            "regularization_state": self.regularization_states.get(conversation_id, {}),
            "updated_at": datetime.utcnow().isoformat(),
        }

        try:
            with open(self._conversation_state_path(conversation_id), "w", encoding="utf-8") as state_file:
                json.dump(snapshot, state_file, ensure_ascii=True)
        except Exception as exc:
            logger.warning("Failed to persist conversation snapshot for %s: %s", conversation_id, exc)

    def restore_persisted_conversation_snapshot(self, conversation_id: str):
        if not self.enable_conversation_file_logging:
            return

        path = self._conversation_state_path(conversation_id)
        if not os.path.exists(path):
            return

        try:
            with open(path, "r", encoding="utf-8") as state_file:
                snapshot = json.load(state_file)
        except Exception as exc:
            logger.warning("Failed to restore conversation snapshot for %s: %s", conversation_id, exc)
            return

        messages = snapshot.get("messages")
        if conversation_id not in self.conversations and isinstance(messages, list):
            self.conversations[conversation_id] = messages

        leave_state = snapshot.get("leave_state")
        if conversation_id not in self.leave_application_states and isinstance(leave_state, dict) and leave_state:
            self.leave_application_states[conversation_id] = leave_state

        wfh_state = snapshot.get("wfh_state")
        if conversation_id not in self.wfh_states and isinstance(wfh_state, dict) and wfh_state:
            self.wfh_states[conversation_id] = wfh_state

        regularization_state = snapshot.get("regularization_state")
        if (
            conversation_id not in self.regularization_states
            and isinstance(regularization_state, dict)
            and regularization_state
        ):
            self.regularization_states[conversation_id] = regularization_state

    def delete_persisted_conversation_snapshot(self, conversation_id: str):
        path = self._conversation_state_path(conversation_id)
        if not os.path.exists(path):
            return

        try:
            os.remove(path)
        except Exception as exc:
            logger.warning("Failed to delete conversation snapshot for %s: %s", conversation_id, exc)

    def log_conversation_event(self, conversation_id: str, event_type: str, payload: Dict[str, Any]):
        if not self.enable_conversation_file_logging:
            return

        try:
            log_entry = {
                "timestamp": datetime.now().isoformat(),
                "event_type": event_type,
                "conversation_id": conversation_id,
                "payload": payload,
            }
            with open(self._conversation_log_path(conversation_id), "a", encoding="utf-8") as log_file:
                log_file.write(json.dumps(log_entry, ensure_ascii=False, default=str) + "\n")
        except Exception as exc:
            logger.warning("Failed to write conversation log for %s: %s", conversation_id, exc)
