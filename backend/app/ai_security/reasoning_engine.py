"""
Core AI Security Reasoning Engine for Domain C.
Coordinates prompt construction, provider inference, strict schema parsing,
evidence-grounding validation, threat assessment, and explicit offline fallback.
"""

from typing import Optional, Tuple

from backend.app.ai_security.config import AISecurityConfig
from backend.app.ai_security.context_builder import ScopedSecurityContext
from backend.app.ai_security.evidence_validator import validate_evidence_grounding
from backend.app.ai_security.exceptions import (
    MalformedModelOutputError,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from backend.app.ai_security.fallback import build_deterministic_fallback
from backend.app.ai_security.prompt_builder import build_reasoning_prompt
from backend.app.ai_security.provider import AIModelProvider
from backend.app.ai_security.response_parser import parse_model_response
from backend.app.ai_security.schemas import AIReasoningResponse, OperatingState
from backend.app.ai_security.threat_assessment import apply_threat_assessment


class AISecurityReasoningEngine:
    """Stateless reasoning pipeline with explicit provider fallback."""

    def __init__(self, provider: AIModelProvider, config: Optional[AISecurityConfig] = None) -> None:
        self.provider = provider
        self.config = config or AISecurityConfig.from_env()

    def reason(
        self,
        context: ScopedSecurityContext,
        strict_evidence: bool = False,
    ) -> Tuple[AIReasoningResponse, Optional[str]]:
        info = self.provider.get_model_info()
        prov_name = info.get("provider", self.config.provider)
        model_name = info.get("model", self.config.model)

        if not self.config.enabled:
            if not self.config.fallback_enabled:
                raise ProviderUnavailableError("AI reasoning disabled and fallback disabled")
            fb = build_deterministic_fallback(
                context, OperatingState.DISABLED, prov_name, model_name, "BASTIONX_AI_ENABLED=false"
            )
            return fb, "AI reasoning disabled"

        sys_instr, user_prompt, injection_flags = build_reasoning_prompt(context)

        try:
            gen = self.provider.generate(
                system_instruction=sys_instr,
                user_prompt=user_prompt,
                max_output_tokens=self.config.max_output_tokens,
            )
            parsed = parse_model_response(
                raw_text=gen.raw_text,
                incident_id=context.incident_id,
                provider=gen.provider,
                model=gen.model,
                latency_ms=gen.latency_ms,
                token_usage=gen.token_usage,
            )
            validated, warnings = validate_evidence_grounding(parsed, context, strict=strict_evidence)
            if injection_flags:
                validated.uncertainties = list(
                    dict.fromkeys(
                        [
                            *validated.uncertainties,
                            f"Untrusted telemetry contained prompt-injection pattern(s): {', '.join(injection_flags)}",
                        ]
                    )
                )
            assessed = apply_threat_assessment(validated, context, unverified_warnings=len(warnings))
            return assessed, None
        except (ProviderTimeoutError, ProviderUnavailableError, MalformedModelOutputError) as exc:
            if not self.config.fallback_enabled:
                raise
            op_state = (
                OperatingState.DEGRADED
                if isinstance(exc, (ProviderTimeoutError, MalformedModelOutputError))
                else OperatingState.OFFLINE
            )
            fb = build_deterministic_fallback(context, op_state, prov_name, model_name, str(exc))
            if injection_flags:
                fb.uncertainties.append(f"Prompt-injection attempt detected in telemetry: {', '.join(injection_flags)}")
            return fb, str(exc)
