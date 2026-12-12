"""
Structured Response Parser for Domain C.
Extracts JSON from model output and enforces strict Pydantic validation.
"""

import json
import re

from pydantic import ValidationError

from backend.app.ai_security.exceptions import MalformedModelOutputError
from backend.app.ai_security.schemas import (
    AIReasoningResponse,
    ModelMetadataOutput,
    OperatingState,
    ResponseOrigin,
)

_FENCE_RE = re.compile(r"```(?:json)?\s*([\[{].*[\]}])\s*```", re.DOTALL | re.IGNORECASE)


def parse_model_response(
    raw_text: str,
    incident_id: str,
    provider: str,
    model: str,
    latency_ms: float,
    token_usage: dict,
) -> AIReasoningResponse:
    text = (raw_text or "").strip()
    if not text:
        raise MalformedModelOutputError("Model returned empty response")

    m = _FENCE_RE.search(text)
    if m:
        text = m.group(1).strip()

    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MalformedModelOutputError(f"Model output is not valid JSON: {exc}") from exc

    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        data = data[0]

    if not isinstance(data, dict):
        raise MalformedModelOutputError("Model output JSON root must be an object")

    data["incident_id"] = incident_id
    data["model_metadata"] = ModelMetadataOutput(
        provider=provider,
        model=model,
        origin=ResponseOrigin.AI_INFERENCE,
        operating_state=OperatingState.ONLINE,
        latency_ms=latency_ms,
        token_usage=token_usage,
    ).model_dump()

    try:
        return AIReasoningResponse.model_validate(data)
    except ValidationError as exc:
        raise MalformedModelOutputError(f"Model output failed schema validation: {exc}") from exc
