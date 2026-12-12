"""
Validated Pydantic Schemas for Domain C AI Security Reasoning.
Distinguishes observed evidence, AI interpretation, proposed defense, and fallback origins.
"""

from enum import Enum
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class OperatingState(str, Enum):
    ONLINE = "ONLINE"
    DEGRADED = "DEGRADED"
    OFFLINE = "OFFLINE"
    DISABLED = "DISABLED"


class ResponseOrigin(str, Enum):
    AI_INFERENCE = "AI_INFERENCE"
    DETERMINISTIC_FALLBACK = "DETERMINISTIC_FALLBACK"
    CACHED = "CACHED"
    UNAVAILABLE = "UNAVAILABLE"


class ThreatAssessmentOutput(BaseModel):
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
    confidence: float = Field(..., ge=0.0, le=1.0)
    calibrated_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reasoning: str = Field(..., min_length=1)


class AttackAnalysisOutput(BaseModel):
    techniques: List[str] = Field(default_factory=list)
    attack_stage: str = Field(..., min_length=1)
    observed_behaviors: List[str] = Field(default_factory=list)


class EvidenceItem(BaseModel):
    evidence_id: str = Field(..., min_length=1)
    source: str = Field(..., min_length=1)
    observation: str = Field(..., min_length=1)
    supports: str = Field(..., min_length=1)
    verified: bool = True


class RecommendedActionOutput(BaseModel):
    action_type: Literal[
        "edge_rate_limit_level",
        "connection_limit_level",
        "app_quota_level",
        "auth_throttle_level",
        "app_concurrency_level",
        "segmentation_mode",
        "egress_limit_level",
        "workload_priority_level",
    ]
    target_level: int = Field(..., ge=0, le=2)
    rationale: str = Field(..., min_length=1)
    expected_effect: str = Field(..., min_length=1)
    risk: Literal["LOW", "MEDIUM", "HIGH"]
    requires_approval: bool = True


class ModelMetadataOutput(BaseModel):
    provider: str
    model: str
    origin: ResponseOrigin
    operating_state: OperatingState
    prompt_version: str = "s4-v1"
    latency_ms: Optional[float] = None
    token_usage: Dict[str, int] = Field(default_factory=dict)


class AIReasoningResponse(BaseModel):
    reasoning_id: Optional[str] = None
    incident_id: str
    summary: str = Field(..., min_length=1)
    threat_assessment: ThreatAssessmentOutput
    attack_analysis: AttackAnalysisOutput
    evidence: List[EvidenceItem] = Field(default_factory=list)
    uncertainties: List[str] = Field(default_factory=list)
    recommended_actions: List[RecommendedActionOutput] = Field(default_factory=list)
    additional_data_required: List[str] = Field(default_factory=list)
    validation_status: Literal["VERIFIED", "UNVERIFIED_EVIDENCE", "FALLBACK", "REJECTED"] = "VERIFIED"
    model_metadata: ModelMetadataOutput


class RecommendationSubmissionResult(BaseModel):
    recommendation_id: str
    action_vector: List[int]
    execution_id: str
    approval_id: str
    defense_state: str
    approval_status: str
    ddps_approved: bool
    rejected_reasons: List[str] = Field(default_factory=list)


class ProviderHealthStatus(BaseModel):
    operating_state: OperatingState
    provider: str
    model: str
    credentials_configured: bool
    healthy: bool
    latency_ms: Optional[float] = None
    detail: str


class ExecutionClassification(str, Enum):
    AI_INFERENCE = "AI_INFERENCE"
    DETERMINISTIC_FALLBACK = "DETERMINISTIC_FALLBACK"
    PROVIDER_ERROR = "PROVIDER_ERROR"
    SKIPPED = "SKIPPED"


class EvaluationCaseResult(BaseModel):
    case_id: str
    scenario_type: str
    provider: str = ""
    model: str = ""
    execution_classification: ExecutionClassification
    provider_request_status: str = "UNKNOWN"
    retry_count: int = 0
    circuit_state: str = "CLOSED"
    schema_valid: bool
    evidence_valid: bool
    technique_precision: float
    technique_recall: float
    unsupported_claims: int
    ddps_compatible: bool
    latency_ms: float
    origin: ResponseOrigin
    failure_reason: Optional[str] = None


class FallbackMetricsSummary(BaseModel):
    fallback_count: int = 0
    fallback_reasons: Dict[str, int] = Field(default_factory=dict)
    median_latency_ms: Optional[float] = None
    output_schema_valid_rate: Optional[float] = None
    ddps_safety_rate: Optional[float] = None


class ProviderReliabilitySummary(BaseModel):
    total_attempts: int = 0
    successful_requests: int = 0
    http_429_count: int = 0
    http_500_count: int = 0
    http_502_count: int = 0
    http_503_count: int = 0
    http_504_count: int = 0
    read_timeout_count: int = 0
    connection_failure_count: int = 0
    retry_success_count: int = 0
    circuit_breaker_openings: int = 0
    provider_recovery_count: int = 0


class EvaluationSuiteSummary(BaseModel):
    total_cases: int
    ai_inference_cases: int = 0
    fallback_cases: int = 0
    provider_error_cases: int = 0
    skipped_cases: int = 0
    live_metrics_available: bool = False
    schema_valid_rate: Optional[float] = None
    evidence_validity_rate: Optional[float] = None
    mean_technique_precision: Optional[float] = None
    mean_technique_recall: Optional[float] = None
    unsupported_claim_rate: Optional[float] = None
    ddps_compatibility_rate: Optional[float] = None
    median_latency_ms: Optional[float] = None
    p95_latency_ms: Optional[float] = None
    fallback_metrics: FallbackMetricsSummary = Field(default_factory=FallbackMetricsSummary)
    provider_reliability: ProviderReliabilitySummary = Field(default_factory=ProviderReliabilitySummary)
    cases: List[EvaluationCaseResult] = Field(default_factory=list)
