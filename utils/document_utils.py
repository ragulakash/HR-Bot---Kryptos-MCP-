import base64
import binascii
import re
from typing import Any, Dict, Optional, Tuple


def invalid_document_response(label: str = "medical document") -> Dict[str, Any]:
    return {
        "success": False,
        "error": f"Invalid {label}",
        "message": (
            f"The {label} you uploaded is not valid base64. "
            "Please upload the file again as a valid base64 string or data URI."
        ),
    }


def normalize_document_input(
    document_value: Optional[str],
    label: str = "medical document",
    strict: bool = False,
) -> Tuple[Optional[str], Optional[Dict[str, Any]]]:
    """Validates and normalizes document uploads (base64, data URIs, or URLs)."""
    if document_value is None:
        return None, None
    if not isinstance(document_value, str):
        return None, invalid_document_response(label)

    normalized_text = document_value.strip()
    if not normalized_text:
        return None, None

    lowered = normalized_text.lower()
    if lowered.startswith("http://") or lowered.startswith("https://"):
        return normalized_text, None
    if re.search(r"\.(pdf|jpg|jpeg|png)(?:\?.*)?$", lowered):
        return normalized_text, None

    compact_text = re.sub(r"\s+", "", normalized_text)
    if compact_text.lower().startswith("data:"):
        if "," not in compact_text:
            return None, invalid_document_response(label)
        header, encoded_value = compact_text.split(",", 1)
        if ";base64" not in header.lower():
            return None, invalid_document_response(label)
        base64_candidate = encoded_value.replace("-", "+").replace("_", "/")
        base64_candidate += "=" * (-len(base64_candidate) % 4)
        try:
            base64.b64decode(base64_candidate, validate=True)
        except (binascii.Error, ValueError):
            return None, invalid_document_response(label)
        return f"{header},{encoded_value}", None

    if len(compact_text) >= 128 and re.fullmatch(r"[A-Za-z0-9+/=_-]+", compact_text):
        base64_candidate = compact_text.replace("-", "+").replace("_", "/")
        base64_candidate += "=" * (-len(base64_candidate) % 4)
        try:
            base64.b64decode(base64_candidate, validate=True)
        except (binascii.Error, ValueError):
            return None, invalid_document_response(label)
        return compact_text, None

    if strict:
        return None, invalid_document_response(label)
    return normalized_text, None

