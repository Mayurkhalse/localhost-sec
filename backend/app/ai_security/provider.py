"""
Abstract AI Model Provider Interface for Domain C.
"""

import asyncio
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Dict, Optional

from pydantic import BaseModel, Field

from backend.app.ai_security.schemas import ProviderHealthStatus


class ProviderGenerationResult(BaseModel):
    raw_text: str
    provider: str
    model: str
    latency_ms: float
    token_usage: Dict[str, int] = Field(default_factory=dict)
    execution_classification: str = "AI_INFERENCE"
    request_id: Optional[str] = None
    error_classification: Optional[str] = None
    timestamp: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class AIModelProvider(ABC):
    """Abstract interface separating reasoning logic from model-serving transport."""

    @abstractmethod
    def generate(
        self, system_instruction: str, user_prompt: str, max_output_tokens: int = 1024
    ) -> ProviderGenerationResult:
        """Executes inference and returns raw model text + latency/token metadata."""

    async def agenerate(
        self, system_instruction: str, user_prompt: str, max_output_tokens: int = 1024
    ) -> ProviderGenerationResult:
        """Asynchronous inference wrapper preserving provider independence."""
        return await asyncio.to_thread(self.generate, system_instruction, user_prompt, max_output_tokens)

    @abstractmethod
    def health_check(self) -> ProviderHealthStatus:
        """Checks provider readiness without exposing credentials."""

    @abstractmethod
    def get_model_info(self) -> Dict[str, str]:
        """Returns non-sensitive provider and model metadata."""

    @abstractmethod
    def close(self) -> None:
        """Releases underlying HTTP client connections."""
