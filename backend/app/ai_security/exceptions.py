"""Domain-specific exceptions for BastionX AI Security Reasoning."""


class AISecurityError(Exception):
    """Base error for Domain C AI Security Reasoning."""


class AIConfigurationError(AISecurityError):
    """Raised when AI provider configuration is invalid."""


class ProviderUnavailableError(AISecurityError):
    """Raised when the configured AI model provider cannot be reached or has no credentials."""


class ProviderTimeoutError(AISecurityError):
    """Raised when the AI provider times out after bounded retries."""


class MalformedModelOutputError(AISecurityError):
    """Raised when the model returns non-JSON or schema-invalid output."""


class EvidenceValidationError(AISecurityError):
    """Raised when model output fails evidence-grounding validation."""


class PromptInjectionDetectedError(AISecurityError):
    """Raised when untrusted input attempts to override system instructions or trigger unauthorized tools."""
