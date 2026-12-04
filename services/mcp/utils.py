"""Shared, stateless helpers used across the leave/WFH/regularization
services and the chat orchestrator: base64/document handling, message-intent
detection, LangChain message + tool-payload serialization, and free-text
date/reason/follow-up parsing."""

import base64
import binascii
import json
import logging
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Document / attachment handling (medical documents for leave & WFH)
# ---------------------------------------------------------------------------

def invalid_document_message(label: str = "medical document") -> str:
    return (
        f"The {label} you uploaded is not valid base64. "
        "Please upload the file again as a valid base64 string or data URI."
    )


def normalize_base64_document(encoded_value: str, label: str = "medical document") -> tuple[Optional[str], Optional[str]]:
    compact_value = re.sub(r"\s+", "", encoded_value or "")
    if not compact_value:
        return None, None

    normalized_value = compact_value.replace("-", "+").replace("_", "/")
    normalized_value += "=" * (-len(normalized_value) % 4)

    try:
        base64.b64decode(normalized_value, validate=True)
    except (binascii.Error, ValueError):
        return None, invalid_document_message(label)

    return compact_value, None


def extract_supporting_document(message: str, label: str = "medical document") -> tuple[Optional[str], Optional[str]]:
    text = (message or "").strip()
    if not text:
        return None, None

    lowered = text.lower()
    if lowered in {"none", "no", "no document", "remove document", "remove medical document"}:
        return None, None
    if lowered.startswith("http://") or lowered.startswith("https://"):
        return text, None
    if re.search(r"\.(pdf|jpg|jpeg|png)(?:\?.*)?$", lowered):
        return text, None

    compact_text = re.sub(r"\s+", "", text)
    if compact_text.lower().startswith("data:"):
        if "," not in compact_text:
            return None, invalid_document_message(label)
        header, encoded_value = compact_text.split(",", 1)
        if ";base64" not in header.lower():
            return None, invalid_document_message(label)
        normalized_value, error_message = normalize_base64_document(encoded_value, label=label)
        if error_message:
            return None, error_message
        return f"{header},{normalized_value}", None

    if len(compact_text) >= 128:
        if not re.fullmatch(r"[A-Za-z0-9+/=_-]+", compact_text):
            return None, invalid_document_message(label)
        normalized_value, error_message = normalize_base64_document(compact_text, label=label)
        if error_message:
            return None, error_message
        return normalized_value, None

    return None, None


def describe_supporting_document(document: Optional[str]) -> Optional[str]:
    if not document:
        return None

    normalized_value = document.strip()
    lowered = normalized_value.lower()

    if lowered.startswith("http://") or lowered.startswith("https://"):
        return "URL attached"
    if lowered.startswith("data:"):
        header = normalized_value.split(",", 1)[0]
        mime_type = header[5:].split(";", 1)[0] if header.startswith("data:") else ""
        if mime_type:
            return f"{mime_type} base64 attached"
        return "Base64 document attached"
    if re.search(r"\.(pdf|jpg|jpeg|png)(?:\?.*)?$", lowered):
        return os.path.basename(normalized_value)
    if len(re.sub(r"\s+", "", normalized_value)) >= 128:
        return "Base64 document attached"
    return "Document attached"


def build_attachment_follow_up(label: str = "Upload Attachment") -> list[str]:
    return [label]


def looks_like_document_payload(message: Optional[str]) -> bool:
    if not isinstance(message, str):
        return False
    document_value, document_error = extract_supporting_document(
        message,
        label="medical document",
    )
    return bool(document_value or document_error)


# ---------------------------------------------------------------------------
# Message-intent detection (which domain flow a user message belongs to)
# ---------------------------------------------------------------------------

def is_wfh_intent(message: str) -> bool:
    normalized = re.sub(r"\s+", " ", message.strip().lower())
    if not normalized:
        return False
    if looks_like_document_payload(message):
        return False
    keywords = (
        "wfh",
        "work from home",
        "work-from-home",
        "workfromhome",
    )
    return any(keyword in normalized for keyword in keywords)


def is_leave_intent(message: str) -> bool:
    normalized = re.sub(r"\s+", " ", message.strip().lower())
    if not normalized:
        return False
    if looks_like_document_payload(message):
        return False
    if is_wfh_intent(normalized):
        return False
    return "leave" in normalized


def is_regularization_intent(message: str) -> bool:
    normalized = re.sub(r"\s+", " ", message.strip().lower())
    if not normalized:
        return False
    if is_wfh_intent(normalized) or is_leave_intent(normalized):
        return False
    if "regularization" in normalized or "regularise" in normalized or "regularize" in normalized:
        return True
    if "attendance" in normalized:
        return True
    return False


# ---------------------------------------------------------------------------
# LangChain message / MCP tool-payload serialization
# ---------------------------------------------------------------------------

def extract_list_items(payload: Any) -> List[Dict[str, Any]]:
    """Extract a list of dict records from a tool payload shaped as either a
    bare list or a dict with one of the common container keys. Shared by the
    leave and WFH flows (the monolith had byte-identical `_extract_leave_items`
    / `_extract_wfh_items` methods)."""
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict):
        for key in ("items", "data", "records", "list", "result"):
            if isinstance(payload.get(key), list):
                return [item for item in payload[key] if isinstance(item, dict)]
    return []


def extract_message_content(content: Any) -> Any:
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text") or item.get("content")
                parts.append(text if text is not None else json.dumps(item, default=str))
            else:
                parts.append(str(item))
        return "\n".join(part for part in parts if part)
    return content


def parse_tool_payload(content: Any) -> Any:
    normalized_content = extract_message_content(content)
    if isinstance(normalized_content, (dict, list)):
        return normalized_content
    if not isinstance(normalized_content, str):
        return {}

    raw_text = normalized_content.strip()
    if not raw_text:
        return {}

    try:
        return json.loads(raw_text)
    except json.JSONDecodeError:
        return {"raw": raw_text}


def normalize_direct_tool_result(result: Any) -> Any:
    if isinstance(result, dict):
        return result

    if isinstance(result, list):
        if all(isinstance(item, dict) for item in result):
            for item in result:
                if item.get("type") == "text" and "text" in item:
                    parsed = parse_tool_payload(item.get("text"))
                    if parsed:
                        return parsed
        return result

    parsed = parse_tool_payload(result)
    return parsed if parsed else result


def make_json_safe(value: Any) -> Any:
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(key): make_json_safe(val) for key, val in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [make_json_safe(item) for item in value]
    return str(value)


def serialize_message(msg: Any) -> Dict[str, Any]:
    if isinstance(msg, dict):
        return make_json_safe(msg)

    serialized = {
        "message_class": msg.__class__.__name__,
        "type": getattr(msg, "type", None),
        "name": getattr(msg, "name", None),
        "tool_call_id": getattr(msg, "tool_call_id", None),
        "content": extract_message_content(getattr(msg, "content", None)),
        "tool_calls": getattr(msg, "tool_calls", None),
        "additional_kwargs": getattr(msg, "additional_kwargs", None),
        "response_metadata": getattr(msg, "response_metadata", None),
        "id": getattr(msg, "id", None),
    }
    return make_json_safe(serialized)


def serialize_messages(messages: List[Any]) -> List[Dict[str, Any]]:
    return [serialize_message(message) for message in messages]


def extract_tool_interactions(messages: List[Any]) -> List[Dict[str, Any]]:
    interactions: List[Dict[str, Any]] = []

    for msg in messages:
        tool_calls = getattr(msg, "tool_calls", None)
        if tool_calls:
            for tool_call in tool_calls:
                interactions.append(
                    make_json_safe(
                        {
                            "phase": "request",
                            "tool_name": tool_call.get("name"),
                            "tool_call_id": tool_call.get("id"),
                            "args": tool_call.get("args", {}),
                        }
                    )
                )

        message_type = getattr(msg, "type", None)
        tool_call_id = getattr(msg, "tool_call_id", None)
        tool_name = getattr(msg, "name", None)
        if message_type == "tool" or tool_call_id or tool_name:
            interactions.append(
                make_json_safe(
                    {
                        "phase": "response",
                        "tool_name": tool_name,
                        "tool_call_id": tool_call_id,
                        "content": parse_tool_payload(getattr(msg, "content", None)),
                    }
                )
            )

    return interactions


def is_user_friendly_error_message(message: Optional[str]) -> bool:
    if not message:
        return False
    normalized = message.strip()
    if not normalized:
        return False
    lower = normalized.lower()
    if re.fullmatch(r"http\s+\d+", lower):
        return False
    if lower in {"bad request", "internal server error", "request failed", "failed", "error"}:
        return False
    if any(token in lower for token in ("traceid", "correlation", "exception", "stack", "path")):
        return False
    if len(normalized) > 240:
        return False
    if "{" in normalized and "}" in normalized:
        return False
    return True


def extract_tool_error_message(tool_result: Any, fallback: str) -> str:
    if not isinstance(tool_result, dict):
        return fallback

    candidates: List[str] = []

    def add_candidate(value: Any):
        if isinstance(value, str):
            candidate = value.strip()
            if candidate:
                candidates.append(candidate)

    add_candidate(tool_result.get("message"))

    details = tool_result.get("details")
    details_payload: Optional[Dict[str, Any]] = None
    details_raw: Optional[str] = None
    if isinstance(details, dict):
        details_payload = details
    elif isinstance(details, str):
        parsed = parse_tool_payload(details)
        if isinstance(parsed, dict) and "raw" in parsed and len(parsed) == 1:
            details_raw = parsed.get("raw")
        elif isinstance(parsed, dict):
            details_payload = parsed

    if details_payload:
        add_candidate(details_payload.get("message"))
        add_candidate(details_payload.get("error"))
        add_candidate(details_payload.get("title"))
    if details_raw:
        add_candidate(details_raw)

    add_candidate(tool_result.get("error"))

    for candidate in candidates:
        if is_user_friendly_error_message(candidate):
            return candidate

    return fallback


# ---------------------------------------------------------------------------
# Free-text response parsing (dates, reasons, yes/no, follow-up markers)
# ---------------------------------------------------------------------------

def is_affirmative_response(message: str) -> bool:
    normalized = message.strip().lower()
    return normalized in {
        "yes",
        "yes, apply",
        "yes apply",
        "sure",
        "proceed",
        "continue",
        "confirm",
        "okay",
        "ok",
        "yes, continue with loss of pay",
    }


def is_negative_response(message: str) -> bool:
    normalized = message.strip().lower()
    return normalized in {
        "no",
        "no, cancel",
        "cancel",
        "stop",
        "do not proceed",
    }


def reason_is_explicitly_medical(reason: Optional[str]) -> bool:
    normalized_reason = re.sub(r"\s+", " ", (reason or "").strip().lower())
    return normalized_reason == "medical"


def parse_date_token(
    date_text: str,
    default_year: Optional[int] = None,
) -> Optional[str]:
    cleaned = re.sub(r"^\s*(?:on|for|from)\s+", "", date_text.strip(), flags=re.IGNORECASE)
    cleaned = re.sub(r"(\d{1,2})(st|nd|rd|th)", r"\1", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.rstrip(".")
    current_year = datetime.now().year
    parse_attempts = [
        ("%Y-%m-%d", cleaned),
        ("%B %d, %Y", cleaned),
        ("%b %d, %Y", cleaned),
        ("%B %d %Y", cleaned),
        ("%b %d %Y", cleaned),
        ("%d %B %Y", cleaned),
        ("%d %b %Y", cleaned),
    ]

    if default_year is None:
        default_year = current_year

    parse_attempts.extend([
        ("%B %d, %Y", f"{cleaned}, {default_year}"),
        ("%b %d, %Y", f"{cleaned}, {default_year}"),
        ("%B %d %Y", f"{cleaned} {default_year}"),
        ("%b %d %Y", f"{cleaned} {default_year}"),
        ("%d %B %Y", f"{cleaned} {default_year}"),
        ("%d %b %Y", f"{cleaned} {default_year}"),
    ])

    for fmt, value in parse_attempts:
        try:
            return datetime.strptime(value, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue

    return None


def format_date_range_text(from_date: str, to_date: str) -> str:
    """Format a from/to date pair as human-readable text. Shared by the leave
    and WFH flows (originally only named "leave" in the monolith, but the
    logic itself has no leave-specific behavior)."""
    formatted_from_date = datetime.strptime(from_date, "%Y-%m-%d").strftime("%B %d, %Y")
    formatted_to_date = datetime.strptime(to_date, "%Y-%m-%d").strftime("%B %d, %Y")
    return formatted_from_date if from_date == to_date else f"{formatted_from_date} to {formatted_to_date}"


def parse_leave_date_range(date_text: str) -> tuple[Optional[str], Optional[str]]:
    cleaned = re.sub(r"\s+", " ", date_text.strip())
    if not cleaned:
        return None, None

    parts = re.split(r"\s+(?:to|and)\s+|\s+-\s+", cleaned, maxsplit=1, flags=re.IGNORECASE)
    if len(parts) == 1:
        parsed_date = parse_date_token(parts[0])
        return parsed_date, parsed_date

    end_date = parse_date_token(parts[1])
    default_year = int(end_date[:4]) if end_date else datetime.now().year
    start_date = parse_date_token(parts[0], default_year=default_year)

    if start_date and end_date:
        return start_date, end_date

    return None, None


def extract_reason_from_message(
    message: str,
    leave_state: Dict[str, Any],
    allow_plain_text: bool = False,
) -> Optional[str]:
    """Extract a reason from free text, using `leave_state` (the conversation's
    leave_application_states entry) to resolve "same reason" references.

    Note: this is shared by both the leave flow and the regularization flow
    (the regularization flow reuses the leave conversation's state here to
    resolve date/reason follow-ups), matching the original monolith's behavior.
    """
    normalized_message = message.strip()
    if not normalized_message:
        return None

    last_leave_request = leave_state.get("last_leave_request") or {}
    current_reason = leave_state.get("leave_reason") or last_leave_request.get("leave_reason")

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


def extract_dates_from_message(
    message: str,
    leave_state: Dict[str, Any],
) -> tuple[Optional[str], Optional[str]]:
    """Extract a from/to date pair from free text, using `leave_state` (the
    conversation's leave_application_states entry) to resolve "same date"
    references. Shared by both the leave flow and the regularization flow.
    """
    last_leave_request = leave_state.get("last_leave_request") or {}
    normalized_message = message.strip()

    if re.search(r"\bsame date\b", normalized_message, re.IGNORECASE):
        from_date = leave_state.get("from_date") or last_leave_request.get("from_date")
        to_date = leave_state.get("to_date") or last_leave_request.get("to_date")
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


def parse_follow_ups(response_text: str) -> tuple[str, Optional[List[str]]]:
    """
    Parse follow-up suggestions from LLM response
    Format: [FOLLOW_UP: ["option1", "option2", "option3"]]
    """
    pattern = r'\[FOLLOW_UP:\s*(\[.*?\])\]'
    match = re.search(pattern, response_text, re.IGNORECASE | re.DOTALL)

    if match:
        try:
            follow_up_json = match.group(1)
            follow_ups = json.loads(follow_up_json)

            clean_response = re.sub(pattern, '', response_text, flags=re.IGNORECASE | re.DOTALL).strip()

            logger.info(f" Parsed follow-ups: {follow_ups}")
            return clean_response, follow_ups
        except json.JSONDecodeError as e:
            logger.error(f" Failed to parse follow-ups JSON: {e}")
            return response_text, None

    return response_text, None
