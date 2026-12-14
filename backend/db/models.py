"""
SQLAlchemy ORM Models for localhost (BASTION X).
Encapsulates all 18 PostgreSQL tables across 5 domains:
1. Identity & Virtual Environments
2. MITRE ATT&CK Catalog & AEGIS Mappings
3. Simulations, Observations & Technique Detections
4. PPO RL, DDPS & Defense Actions
5. Gemma 4 Analysis & Evaluation
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from sqlalchemy import (
    Column,
    String,
    Integer,
    BigInteger,
    Boolean,
    DateTime,
    Numeric,
    Text,
    ForeignKey,
    JSON,
    Index,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from backend.db.postgres import Base


# ============================================================================
# DOMAIN 1: IDENTITY & VIRTUAL ENVIRONMENTS
# ============================================================================


class User(Base):
    __tablename__ = "users"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)

    roles = relationship("UserRole", back_populates="user", cascade="all, delete-orphan")


class Role(Base):
    __tablename__ = "roles"

    role_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role_name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)


class UserRole(Base):
    __tablename__ = "user_roles"

    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.user_id", ondelete="CASCADE"), primary_key=True)
    role_id: Mapped[int] = mapped_column(Integer, ForeignKey("roles.role_id", ondelete="CASCADE"), primary_key=True)

    user = relationship("User", back_populates="roles")


class Environment(Base):
    __tablename__ = "environments"

    environment_id = Column(String(32), primary_key=True)  # 'ENV-A', 'ENV-B', 'ENV-C', 'ENV-D'
    name = Column(String(128), nullable=False)
    mode = Column(String(64), nullable=False)  # 'static_baseline', 'adaptive_rl', 'hardened_strict', 'experimental'
    description = Column(Text, nullable=False)
    baseline_topology_template = Column(JSON, default=dict, nullable=False)
    baseline_policy_config = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


# ============================================================================
# DOMAIN 2: MITRE ATT&CK CATALOG & AEGIS MAPPINGS
# ============================================================================


class MitreCatalogVersion(Base):
    __tablename__ = "mitre_catalog_versions"

    version_id = Column(String(64), primary_key=True)
    stix_sha256 = Column(String(64), unique=True, nullable=False)
    source_url = Column(String(512), nullable=False)
    git_commit_tag = Column(String(64), nullable=False)
    imported_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    technique_count = Column(Integer, nullable=False)


class MitreTechnique(Base):
    __tablename__ = "mitre_techniques"

    technique_id = Column(String(32), primary_key=True)
    parent_technique_id = Column(String(32), ForeignKey("mitre_techniques.technique_id"), nullable=True)
    name = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    tactics = Column(JSON, default=list, nullable=False)
    platforms = Column(JSON, default=list, nullable=False)
    is_subtechnique = Column(Boolean, default=False, nullable=False)
    source_modified = Column(DateTime(timezone=True), nullable=True)
    source_version = Column(String(64), ForeignKey("mitre_catalog_versions.version_id"), nullable=True)
    mitre_url = Column(String(512), nullable=False)

    mapping = relationship("MitreMapping", back_populates="technique", uselist=False)


class MitreMapping(Base):
    __tablename__ = "mitre_mappings"

    technique_id = Column(String(32), ForeignKey("mitre_techniques.technique_id", ondelete="CASCADE"), primary_key=True)
    priority_tier = Column(String(8), default="P2", nullable=False)  # 'P0', 'P1', 'P2', 'P3'
    scenario_id = Column(String(64), unique=True, nullable=True)
    detector_id = Column(String(64), nullable=True)
    defense_modules = Column(JSON, default=list, nullable=False)
    simulation_mode = Column(String(32), default="safe_local", nullable=False)
    implementation_status = Column(String(64), default="not_started", nullable=False)
    safety_bounds = Column(JSON, default=dict, nullable=False)
    notes = Column(Text, nullable=True)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)

    technique = relationship("MitreTechnique", back_populates="mapping")


# ============================================================================
# DOMAIN 3: SIMULATIONS, OBSERVATIONS & DETECTIONS
# ============================================================================


class AttackScenario(Base):
    __tablename__ = "attack_scenarios"

    scenario_id = Column(String(64), primary_key=True)
    technique_id = Column(String(32), ForeignKey("mitre_techniques.technique_id"), nullable=False)
    name = Column(String(128), nullable=False)
    target_service = Column(String(64), nullable=False)
    max_duration_seconds = Column(Integer, default=60, nullable=False)
    max_request_rate_rps = Column(Integer, default=50, nullable=False)
    default_parameters = Column(JSON, default=dict, nullable=False)


class SimulationRun(Base):
    __tablename__ = "simulation_runs"

    run_id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    environment_id = Column(String(32), ForeignKey("environments.environment_id"), nullable=False)
    experiment_mode = Column(String(32), nullable=False)  # 'static', 'adaptive'
    scenario_id = Column(String(64), ForeignKey("attack_scenarios.scenario_id"), nullable=False)
    ground_truth_technique_id = Column(String(32), ForeignKey("mitre_techniques.technique_id"), nullable=False)
    catalog_version_id = Column(String(64), ForeignKey("mitre_catalog_versions.version_id"), nullable=False)
    initiated_by = Column(Uuid, ForeignKey("users.user_id"), nullable=True)
    status = Column(String(32), nullable=False)  # 'initializing', 'running', 'completed', 'aborted', 'failed'
    configuration = Column(JSON, default=dict, nullable=False)
    final_topology_snapshot = Column(JSON, nullable=True)
    started_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    ended_at = Column(DateTime(timezone=True), nullable=True)


class TelemetryMetric(Base):
    __tablename__ = "telemetry_metrics"

    metric_id = Column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    run_id = Column(Uuid, ForeignKey("simulation_runs.run_id", ondelete="CASCADE"), nullable=True)
    environment_id = Column(String(32), ForeignKey("environments.environment_id"), nullable=False)
    node_id = Column(String(64), nullable=False)
    recorded_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    cpu_pct = Column(Numeric(5, 2), nullable=False)
    memory_pct = Column(Numeric(5, 2), nullable=False)
    req_per_sec = Column(Numeric(8, 2), nullable=False)
    auth_latency_ms = Column(Numeric(8, 2), nullable=False)
    failed_login_count = Column(Integer, default=0, nullable=False)
    error_rate_pct = Column(Numeric(5, 2), default=0.0, nullable=False)


class SecurityObservation(Base):
    __tablename__ = "security_observations"

    event_id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id = Column(Uuid, ForeignKey("simulation_runs.run_id", ondelete="CASCADE"), nullable=True)
    correlation_id = Column(Uuid, nullable=False)
    observed_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    source = Column(String(64), nullable=False)
    event_type = Column(String(64), nullable=False)
    target_service = Column(String(64), nullable=True)
    source_identity = Column(String(64), nullable=True)
    severity = Column(String(16), nullable=False)  # 'low', 'medium', 'high', 'critical'
    confidence = Column(Numeric(5, 4), default=1.0000, nullable=False)
    metadata_json = Column("metadata", JSON, default=dict, nullable=False)


class TechniqueDetection(Base):
    __tablename__ = "technique_detections"

    detection_id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id = Column(Uuid, ForeignKey("simulation_runs.run_id", ondelete="CASCADE"), nullable=True)
    correlation_id = Column(Uuid, nullable=False)
    inferred_technique_id = Column(String(32), ForeignKey("mitre_techniques.technique_id"), nullable=False)
    detector_id = Column(String(64), nullable=False)
    detected_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    confidence = Column(Numeric(5, 4), nullable=False)
    evidence_event_ids = Column(JSON, default=list, nullable=False)
    analyst_status = Column(String(32), default="unreviewed", nullable=False)


# ============================================================================
# DOMAIN 4: PPO REINFORCEMENT LEARNING, DDPS & DEFENSE ORCHESTRATION
# ============================================================================


class TrainingRun(Base):
    __tablename__ = "training_runs"

    training_id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    algorithm = Column(String(32), default="PPO", nullable=False)
    policy_version = Column(String(64), unique=True, nullable=False)
    total_timesteps = Column(Integer, nullable=False)
    hyperparameters = Column(JSON, default=dict, nullable=False)
    mean_reward = Column(Numeric(10, 4), nullable=True)
    model_checkpoint_path = Column(String(512), nullable=False)
    started_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)


class RLAction(Base):
    __tablename__ = "rl_actions"

    rl_action_id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id = Column(Uuid, ForeignKey("simulation_runs.run_id", ondelete="CASCADE"), nullable=True)
    training_id = Column(Uuid, ForeignKey("training_runs.training_id"), nullable=True)
    correlation_id = Column(Uuid, nullable=False)
    step_number = Column(Integer, nullable=False)
    state_vector = Column(JSON, nullable=False)
    proposed_module = Column(String(64), nullable=False)
    proposed_action = Column(String(64), nullable=False)
    proposed_parameters = Column(JSON, default=dict, nullable=False)
    step_reward = Column(Numeric(8, 4), nullable=True)
    proposed_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class ActionApproval(Base):
    __tablename__ = "action_approvals"

    approval_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("simulation_runs.run_id", ondelete="CASCADE"), nullable=True
    )
    range_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("cyber_ranges.range_id", ondelete="CASCADE"), nullable=True
    )
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="SET NULL"), nullable=True
    )
    rl_action_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("rl_actions.rl_action_id", ondelete="CASCADE"), nullable=True
    )
    correlation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    schema_valid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    parameter_bounds_valid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    security_invariant_valid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    stability_check_valid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    ddps_decision: Mapped[str] = mapped_column(String(32), nullable=False)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    requires_human_approval: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    human_approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, ForeignKey("users.user_id"), nullable=True)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    proposed_action: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    decision_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    validated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class SecurityViolation(Base):
    __tablename__ = "security_violations"

    violation_id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id = Column(Uuid, ForeignKey("simulation_runs.run_id", ondelete="CASCADE"), nullable=True)
    approval_id = Column(Uuid, ForeignKey("action_approvals.approval_id", ondelete="CASCADE"), nullable=False)
    violated_invariant_code = Column(String(64), nullable=False)
    attempted_action = Column(JSON, nullable=False)
    severity = Column(String(16), default="high", nullable=False)
    logged_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class DefenseAction(Base):
    __tablename__ = "defense_actions"

    action_id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id = Column(Uuid, ForeignKey("simulation_runs.run_id", ondelete="CASCADE"), nullable=True)
    approval_id = Column(Uuid, ForeignKey("action_approvals.approval_id"), nullable=False)
    correlation_id = Column(Uuid, nullable=False)
    module_id = Column(String(64), nullable=False)
    action_name = Column(String(64), nullable=False)
    policy_version = Column(String(64), nullable=False)
    requested_by = Column(String(32), nullable=False)  # 'ppo_agent', 'deterministic_policy', 'human_operator'
    approved = Column(Boolean, default=False, nullable=False)
    applied_at = Column(DateTime(timezone=True), nullable=True)
    result = Column(String(32), nullable=False)  # 'applied_verified', 'failed', 'rolled_back'
    rollback_reference = Column(JSON, default=dict, nullable=False)
    audit_metadata = Column(JSON, default=dict, nullable=False)


class DefencePolicy(Base):
    __tablename__ = "defence_policies"

    policy_id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    environment_id = Column(String(32), ForeignKey("environments.environment_id"), nullable=False)
    run_id = Column(Uuid, ForeignKey("simulation_runs.run_id", ondelete="CASCADE"), nullable=True)
    version_num = Column(Integer, nullable=False)
    rate_limit_rps = Column(Integer, nullable=False)
    auth_throttle_threshold = Column(Integer, nullable=False)
    session_ttl_seconds = Column(Integer, nullable=False)
    isolated_nodes = Column(JSON, default=list, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


# ============================================================================
# DOMAIN 5: GEMMA 4 ANALYSIS & STATIC VS. ADAPTIVE EVALUATION
# ============================================================================


class GemmaReport(Base):
    __tablename__ = "gemma_reports"

    report_id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id = Column(Uuid, ForeignKey("simulation_runs.run_id", ondelete="CASCADE"), nullable=True)
    detection_id = Column(Uuid, ForeignKey("technique_detections.detection_id"), nullable=True)
    correlation_id = Column(Uuid, nullable=False)
    model_version = Column(String(64), default="gemma-4-it", nullable=False)
    incident_summary = Column(Text, nullable=False)
    inferred_technique_id = Column(String(32), ForeignKey("mitre_techniques.technique_id"), nullable=True)
    confidence = Column(Numeric(5, 4), nullable=True)
    recommended_modules = Column(JSON, default=list, nullable=False)
    recommended_actions = Column(JSON, default=list, nullable=False)
    explanation_markdown = Column(Text, nullable=False)
    generated_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"

    eval_id = Column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id = Column(Uuid, ForeignKey("simulation_runs.run_id", ondelete="CASCADE"), unique=True, nullable=False)
    environment_id = Column(String(32), ForeignKey("environments.environment_id"), nullable=False)
    technique_id = Column(String(32), ForeignKey("mitre_techniques.technique_id"), nullable=False)
    ground_truth_matched = Column(Boolean, nullable=False)
    detection_time_ms = Column(Numeric(10, 2), nullable=True)
    mitigation_time_ms = Column(Numeric(10, 2), nullable=True)
    legitimate_success_rate = Column(Numeric(5, 4), nullable=True)
    false_positive_rate = Column(Numeric(5, 4), nullable=True)
    latency_p50_ms = Column(Numeric(8, 2), nullable=True)
    latency_p95_ms = Column(Numeric(8, 2), nullable=True)
    recovery_time_ms = Column(Numeric(10, 2), nullable=True)
    blast_radius_fraction = Column(Numeric(5, 4), nullable=True)
    resource_degradation_index = Column(Numeric(5, 4), nullable=True)
    computed_at = Column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


# ============================================================================
# DOMAIN 6: SPRINT 03.1 CYBER-RANGE ORCHESTRATION, AEGIS & HUMAN APPROVALS
# ============================================================================


class CyberRange(Base):
    __tablename__ = "cyber_ranges"

    range_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, ForeignKey("users.user_id"), nullable=True)
    scenario_name: Mapped[str] = mapped_column(String(64), default="black_sky", nullable=False)
    state: Mapped[str] = mapped_column(String(32), default="CREATING", nullable=False)
    network_name: Mapped[str] = mapped_column(String(128), nullable=False)
    isolation_mode: Mapped[str] = mapped_column(String(32), default="internal_bridge", nullable=False)
    topology: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class CyberRangeContainer(Base):
    __tablename__ = "cyber_range_containers"

    container_record_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    range_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("cyber_ranges.range_id", ondelete="CASCADE"), nullable=False
    )
    container_name: Mapped[str] = mapped_column(String(128), nullable=False)
    docker_container_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    service_role: Mapped[str] = mapped_column(String(64), nullable=False)
    image: Mapped[str] = mapped_column(String(128), nullable=False)
    cpu_limit: Mapped[str] = mapped_column(String(16), default="0.5", nullable=False)
    memory_limit: Mapped[str] = mapped_column(String(16), default="256m", nullable=False)
    pids_limit: Mapped[int] = mapped_column(Integer, default=64, nullable=False)
    health_status: Mapped[str] = mapped_column(String(32), default="starting", nullable=False)
    state: Mapped[str] = mapped_column(String(32), default="CREATING", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class SecurityIncident(Base):
    __tablename__ = "security_incidents"

    incident_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    correlation_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False)
    target_service: Mapped[str] = mapped_column(String(64), nullable=False)
    technique_id: Mapped[str] = mapped_column(String(32), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="OPEN", nullable=False)
    detection_count: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class IncidentDetectionLink(Base):
    __tablename__ = "incident_detection_links"

    link_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="CASCADE"), nullable=False
    )
    detection_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("technique_detections.detection_id", ondelete="CASCADE"), nullable=False
    )
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class DefenseExecutionRecord(Base):
    __tablename__ = "defense_executions"

    execution_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    correlation_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="SET NULL"), nullable=True
    )
    approval_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("action_approvals.approval_id", ondelete="SET NULL"), nullable=True
    )
    range_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("cyber_ranges.range_id", ondelete="SET NULL"), nullable=True
    )
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    proposed_action: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    ddps_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class ApprovalAuditLog(Base):
    __tablename__ = "approval_audit_logs"

    audit_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    approval_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("action_approvals.approval_id", ondelete="CASCADE"), nullable=False
    )
    actor_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, ForeignKey("users.user_id"), nullable=True)
    actor_username: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    from_status: Mapped[str] = mapped_column(String(32), nullable=False)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


# ============================================================================
# DOMAIN 7: SPRINT 04 DOMAIN C AI SECURITY REASONING & AUDIT
# ============================================================================


class AIReasoningSession(Base):
    __tablename__ = "ai_reasoning_sessions"

    reasoning_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    incident_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="CASCADE"), nullable=False
    )
    requested_by: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, ForeignKey("users.user_id"), nullable=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(32), default="s4-v1", nullable=False)
    origin: Mapped[str] = mapped_column(String(32), nullable=False)
    operating_state: Mapped[str] = mapped_column(String(32), nullable=False)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    context_evidence_ids: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    latency_ms: Mapped[Optional[float]] = mapped_column(Numeric(10, 2), nullable=True)
    token_usage: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class AIReasoningResult(Base):
    __tablename__ = "ai_reasoning_results"

    result_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reasoning_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("ai_reasoning_sessions.reasoning_id", ondelete="CASCADE"), unique=True, nullable=False
    )
    incident_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="CASCADE"), nullable=False
    )
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(5, 4), nullable=False)
    calibrated_confidence: Mapped[float] = mapped_column(Numeric(5, 4), nullable=False)
    structured_output: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class AIRecommendation(Base):
    __tablename__ = "ai_recommendations"

    recommendation_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reasoning_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("ai_reasoning_sessions.reasoning_id", ondelete="CASCADE"), nullable=False
    )
    incident_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="CASCADE"), nullable=False
    )
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_level: Mapped[int] = mapped_column(Integer, nullable=False)
    risk: Mapped[str] = mapped_column(String(16), nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    approval_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("action_approvals.approval_id", ondelete="SET NULL"), nullable=True
    )
    execution_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("defense_executions.execution_id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(32), default="PROPOSED", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class AIReasoningFeedback(Base):
    __tablename__ = "ai_reasoning_feedback"

    feedback_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reasoning_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("ai_reasoning_sessions.reasoning_id", ondelete="CASCADE"), nullable=False
    )
    submitted_by: Mapped[Optional[uuid.UUID]] = mapped_column(Uuid, ForeignKey("users.user_id"), nullable=True)
    helpful: Mapped[bool] = mapped_column(Boolean, nullable=False)
    accurate: Mapped[bool] = mapped_column(Boolean, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


# ============================================================================
# DOMAIN 6: SPRINT 07 THREAT HUNTING, ANOMALIES, ATTACK GRAPH & INVESTIGATIONS
# ============================================================================


class HuntRecord(Base):
    __tablename__ = "hunt_records"

    hunt_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    hunt_type: Mapped[str] = mapped_column(String(64), nullable=False)
    scope_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    initiated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    query_spec: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    data_sources: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    lookback_hours: Mapped[int] = mapped_column(Integer, default=24, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="CREATED", nullable=False)
    match_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(5, 4), default=0.0, nullable=False)
    mitre_techniques: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    related_incident_ids: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    duration_ms: Mapped[float] = mapped_column(Numeric(10, 2), default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    executed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


class HuntResultRecord(Base):
    __tablename__ = "hunt_results"

    result_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    hunt_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("hunt_records.hunt_id", ondelete="CASCADE"), nullable=False
    )
    evidence_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity: Mapped[str] = mapped_column(String(128), nullable=False)
    technique_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    confidence: Mapped[float] = mapped_column(Numeric(5, 4), default=0.0, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    raw_evidence: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class BehavioralBaseline(Base):
    __tablename__ = "behavioral_baselines"

    baseline_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    scope_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    entity: Mapped[str] = mapped_column(String(128), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(64), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    mean_value: Mapped[float] = mapped_column(Numeric(14, 4), default=0.0, nullable=False)
    m2_value: Mapped[float] = mapped_column(Numeric(18, 4), default=0.0, nullable=False)
    baseline_version: Mapped[str] = mapped_column(String(32), default="behav-v1", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class AnomalyRecord(Base):
    __tablename__ = "anomaly_records"

    anomaly_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    scope_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    entity: Mapped[str] = mapped_column(String(128), nullable=False)
    metric_name: Mapped[str] = mapped_column(String(64), nullable=False)
    observation_window_s: Mapped[int] = mapped_column(Integer, default=300, nullable=False)
    baseline_value: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    observed_value: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    deviation_score: Mapped[float] = mapped_column(Numeric(8, 4), nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(5, 4), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    supporting_events: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    baseline_version: Mapped[str] = mapped_column(String(32), default="behav-v1", nullable=False)
    detected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class AttackGraphMetadata(Base):
    __tablename__ = "attack_graph_metadata"

    graph_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    scope_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="SET NULL"), nullable=True
    )
    node_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    edge_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    neo4j_backed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    degraded: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    build_latency_ms: Mapped[float] = mapped_column(Numeric(10, 2), default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class InvestigationRecord(Base):
    __tablename__ = "investigation_records"

    investigation_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    scope_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="SET NULL"), nullable=True
    )
    target_entity: Mapped[str] = mapped_column(String(128), nullable=False)
    initiated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="OPEN", nullable=False)
    authoritative_severity: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    risk_score: Mapped[float] = mapped_column(Numeric(6, 2), default=0.0, nullable=False)
    attack_stages: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    report_payload: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class InvestigationEvidence(Base):
    __tablename__ = "investigation_evidence"

    item_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("investigation_records.investigation_id", ondelete="CASCADE"), nullable=False
    )
    category: Mapped[str] = mapped_column(String(32), nullable=False)
    source_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(5, 4), default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class InvestigationAuditRecord(Base):
    __tablename__ = "investigation_audit_records"

    audit_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("investigation_records.investigation_id", ondelete="CASCADE"), nullable=False
    )
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    detail: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class AdaptiveDefenseRecommendation(Base):
    __tablename__ = "adaptive_defense_recommendations"

    recommendation_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("investigation_records.investigation_id", ondelete="SET NULL"), nullable=True
    )
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="SET NULL"), nullable=True
    )
    proposed_action: Mapped[Dict[str, int]] = mapped_column(JSON, default=dict, nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(5, 4), nullable=False)
    false_positive_risk: Mapped[str] = mapped_column(String(16), nullable=False)
    reversibility: Mapped[str] = mapped_column(String(32), nullable=False)
    ddps_allowed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    requires_human_approval: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    approval_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("action_approvals.approval_id", ondelete="SET NULL"), nullable=True
    )
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


# ============================================================================
# DOMAIN 7: SPRINT 08 ENTERPRISE MULTI-TENANCY, DURABLE AUDIT & RETENTION
# ============================================================================


class Organization(Base):
    __tablename__ = "organizations"

    org_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)  # ACTIVE | SUSPENDED | ARCHIVED
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class OrganizationMembership(Base):
    __tablename__ = "organization_memberships"

    membership_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("organizations.org_id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False)
    role_name: Mapped[str] = mapped_column(String(64), default="VIEWER", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)  # ACTIVE | REMOVED
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class EnterpriseAuditEvent(Base):
    __tablename__ = "enterprise_audit_events"

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    actor_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    actor_username: Mapped[str] = mapped_column(String(128), nullable=False)
    action: Mapped[str] = mapped_column(String(128), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    correlation_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    outcome: Mapped[str] = mapped_column(String(32), default="SUCCESS", nullable=False)
    before_state: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    after_state: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="api", nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class RetentionPolicy(Base):
    __tablename__ = "retention_policies"

    policy_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    retention_days: Mapped[int] = mapped_column(Integer, default=90, nullable=False)
    legal_hold: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class InvestigationCollaboration(Base):
    __tablename__ = "investigation_collaborations"

    collab_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    investigation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("investigation_records.investigation_id", ondelete="CASCADE"), unique=True, nullable=False
    )
    tenant_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    owner_username: Mapped[str] = mapped_column(String(128), nullable=False)
    assigned_analysts: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    priority: Mapped[str] = mapped_column(String(16), default="MEDIUM", nullable=False)
    internal_notes: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    resolution_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    closed_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


# ============================================================================
# SPRINT 11: AUTONOMOUS DEFENSE INTELLIGENCE & CONTROLLED ORCHESTRATION
# ============================================================================


class AttackForecastRecord(Base):
    __tablename__ = "attack_forecasts"

    forecast_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="SET NULL"), nullable=True
    )
    investigation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("investigation_records.investigation_id", ondelete="SET NULL"), nullable=True
    )
    predicted_technique: Mapped[str] = mapped_column(String(32), nullable=False)
    predicted_tactic: Mapped[str] = mapped_column(String(64), nullable=False)
    supporting_evidence: Mapped[List[Dict[str, Any]]] = mapped_column(JSON, default=list, nullable=False)
    missing_evidence: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(5, 4), default=0.0, nullable=False)
    horizon_hours: Mapped[int] = mapped_column(Integer, default=24, nullable=False)
    provenance: Mapped[str] = mapped_column(String(128), default="mitre_chain_markov_v1", nullable=False)
    epistemic_label: Mapped[str] = mapped_column(String(32), default="PREDICTED", nullable=False)
    uncertainty_note: Mapped[str] = mapped_column(Text, default="", nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ACTIVE", nullable=False)  # ACTIVE | EXPIRED | SUPERSEDED
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class StrategyEvaluationRecord(Base):
    __tablename__ = "strategy_evaluations"

    evaluation_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="SET NULL"), nullable=True
    )
    investigation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("investigation_records.investigation_id", ondelete="SET NULL"), nullable=True
    )
    strategy_name: Mapped[str] = mapped_column(String(64), nullable=False)
    candidate_strategy: Mapped[Dict[str, int]] = mapped_column(JSON, default=dict, nullable=False)
    threat_context: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    expected_effectiveness: Mapped[float] = mapped_column(Numeric(5, 4), default=0.0, nullable=False)
    residual_risk: Mapped[float] = mapped_column(Numeric(5, 4), default=0.0, nullable=False)
    operational_impact: Mapped[float] = mapped_column(Numeric(5, 4), default=0.0, nullable=False)
    resource_cost: Mapped[float] = mapped_column(Numeric(5, 4), default=0.0, nullable=False)
    confidence: Mapped[float] = mapped_column(Numeric(5, 4), default=0.0, nullable=False)
    limitations: Mapped[str] = mapped_column(Text, default="", nullable=False)
    ddps_allowed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    ddps_reasons: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    supporting_evidence: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    recommended_approval_required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class PolicyEvaluationRecord(Base):
    __tablename__ = "policy_evaluations"

    policy_eval_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    policy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    baseline_version: Mapped[str] = mapped_column(String(64), default="baseline-v1", nullable=False)
    evaluation_dataset: Mapped[str] = mapped_column(String(128), default="held_out_t1190_t1048", nullable=False)
    candidate_policy: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    metrics: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    held_out_metrics: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    ddps_passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    safety_passed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), default="EVALUATED", nullable=False
    )  # EVALUATED | REJECTED | PROMOTED | ROLLED_BACK
    rejection_reasons: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    evaluated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    promoted_by: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    promoted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rollback_from_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class AutonomousWorkflowRecord(Base):
    __tablename__ = "autonomous_workflows"

    workflow_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    incident_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("security_incidents.incident_id", ondelete="SET NULL"), nullable=True
    )
    investigation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("investigation_records.investigation_id", ondelete="SET NULL"), nullable=True
    )
    autonomy_level: Mapped[str] = mapped_column(String(32), default="RECOMMEND", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="CREATED", nullable=False)
    steps_completed: Mapped[List[str]] = mapped_column(JSON, default=list, nullable=False)
    partial_results: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approval_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    execution_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class AutonomyPolicyRecord(Base):
    __tablename__ = "autonomy_policies"

    policy_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    max_autonomy_level: Mapped[str] = mapped_column(String(32), default="REQUEST_APPROVAL", nullable=False)
    require_human_approval_for_execution: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


# ============================================================================
# SPRINT 12 — ENTERPRISE SCALE & DISTRIBUTED ARCHITECTURE MODELS
# ============================================================================


class BackgroundJobRecord(Base):
    __tablename__ = "distributed_jobs"
    __table_args__ = (UniqueConstraint("tenant_id", "idempotency_key", name="uq_dist_job_tenant_idem"),)

    job_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    job_type: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_username: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    result: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSON, nullable=True)
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3, nullable=False)
    lease_owner: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    lease_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    fencing_token: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class TransactionalOutboxRecord(Base):
    __tablename__ = "transactional_outbox"

    event_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(64), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(128), nullable=False)
    schema_version: Mapped[str] = mapped_column(String(16), default="1.0", nullable=False)
    payload: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)
    dispatched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("tenant_id", "scope", "idempotency_key", name="uq_idem_tenant_scope_key"),)

    record_id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    tenant_id: Mapped[str] = mapped_column(String(128), default="default", nullable=False)
    scope: Mapped[str] = mapped_column(String(64), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    resource_id: Mapped[str] = mapped_column(String(128), nullable=False)
    response_snapshot: Mapped[Dict[str, Any]] = mapped_column(JSON, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


class DistributedLockRecord(Base):
    __tablename__ = "distributed_locks"

    lock_name: Mapped[str] = mapped_column(String(128), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(128), nullable=False)
    fencing_token: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    lease_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow, nullable=False)


# ============================================================================
# PERFORMANCE INDEXES
# ============================================================================

Index("idx_obs_run_time", SecurityObservation.run_id, SecurityObservation.observed_at)
Index("idx_det_run_tech", TechniqueDetection.run_id, TechniqueDetection.inferred_technique_id)
Index("idx_telemetry_run_node", TelemetryMetric.run_id, TelemetryMetric.node_id, TelemetryMetric.recorded_at)
Index("idx_eval_tech_env", EvaluationResult.technique_id, EvaluationResult.environment_id)
Index("idx_approval_status_exp", ActionApproval.status, ActionApproval.expires_at)
Index("idx_incident_corr_key", SecurityIncident.correlation_key)
Index("idx_hunt_scope_time", HuntRecord.scope_id, HuntRecord.created_at)
Index("idx_anomaly_scope_entity", AnomalyRecord.scope_id, AnomalyRecord.entity, AnomalyRecord.detected_at)
Index("idx_investigation_scope_status", InvestigationRecord.scope_id, InvestigationRecord.status)
Index("idx_org_member_lookup", OrganizationMembership.org_id, OrganizationMembership.user_id)
Index("idx_enterprise_audit_tenant_time", EnterpriseAuditEvent.tenant_id, EnterpriseAuditEvent.recorded_at)
Index("idx_retention_tenant_type", RetentionPolicy.tenant_id, RetentionPolicy.resource_type)
Index("idx_forecast_tenant_time", AttackForecastRecord.tenant_id, AttackForecastRecord.created_at)
Index("idx_strategy_eval_tenant_time", StrategyEvaluationRecord.tenant_id, StrategyEvaluationRecord.created_at)
Index("idx_policy_eval_tenant_status", PolicyEvaluationRecord.tenant_id, PolicyEvaluationRecord.status)
Index("idx_dist_jobs_status_next", BackgroundJobRecord.status, BackgroundJobRecord.next_run_at)
Index("idx_dist_jobs_tenant_created", BackgroundJobRecord.tenant_id, BackgroundJobRecord.created_at)
Index("idx_outbox_status_next", TransactionalOutboxRecord.status, TransactionalOutboxRecord.next_attempt_at)
Index("idx_outbox_tenant_time", TransactionalOutboxRecord.tenant_id, TransactionalOutboxRecord.created_at)
Index(
    "idx_workflow_tenant_idem",
    AutonomousWorkflowRecord.tenant_id,
    AutonomousWorkflowRecord.idempotency_key,
    unique=True,
)
Index("idx_workflow_tenant_status", AutonomousWorkflowRecord.tenant_id, AutonomousWorkflowRecord.status)
