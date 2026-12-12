"""
Abstract AI Model Provider Interface for Domain C.
"""

from abc import ABC, abstractmethod
from typing import Dict

from pydantic import BaseModel, Field

from backend.app.ai_security.schemas import ProviderHealthStatus


class ProviderGenerationResult(BaseModel):
    raw_text: str
    provider: str
    model: str
    latency_ms: float
    token_usage: Dict[str, int] = Field(default_factory=dict)


class AIModelProvider(ABC):
    """Abstract interface separating reasoning logic from model-serving transport."""

    @abstractmethod
    def generate(
        self, system_instruction: str, user_prompt: str, max_output_tokens: int = 1024
    ) -> ProviderGenerationResult:
        """Executes inference and returns raw model text + latency/token metadata."""

    @abstractmethod
    def health_check(self) -> ProviderHealthStatus:
        """Checks provider readiness without exposing credentials."""

    @abstractmethod
    def get_model_info(self) -> Dict[str, str]:
        """Returns non-sensitive provider and model metadata."""

    @abstractmethod
    def close(self) -> None:
        """Releases underlying HTTP client connections."""
