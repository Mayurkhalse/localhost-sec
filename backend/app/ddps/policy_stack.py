"""
Dynamic Defensive Policy Stack (DDPS) & Invariant Validator.
Implements 5-stage validation, Security Invariants Ω1–Ω5, and automatic rollback
when error rate exceeds 80% (error_rate > 0.80).
"""

import copy
import math
import threading
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

from backend.app.schemas.models import DDPSValidationResult, DefensiveActionProposal
from backend.app.telemetry.redis_broker import broker


class InvariantCheckResult(BaseModel):
    """Structured result for a single Ω invariant validation."""

    invariant_code: str
    passed: bool
    reason: Optional[str] = None
    affected_resource: str


class PolicyViolationRecord(BaseModel):
    """Auditable record of a DDPS security invariant violation."""

    invariant_code: str
    reason: str
    affected_resource: str
    attempted_action: Dict[str, int]
    step: int
    severity: str = "high"


class RollbackResult(BaseModel):
    """Structured result of an automatic or manual policy rollback evaluation."""

    triggered: bool
    success: bool
    step: int
    error_rate: float
    threshold: float = 0.80
    reason: str
    affected_actions: List[str] = Field(default_factory=list)
    restored_policy: Optional[Dict[str, int]] = None
    error: Optional[str] = None


class DynamicDefensivePolicyStack:
    """
    Safety-controlled interface between RL agent and network environment.
    Translates abstract actions into bounded defensive controls, enforces
    hard security invariants (Ω1–Ω5), and performs automatic rollback on >80% error rate.
    """

    ROLLBACK_ERROR_THRESHOLD = 0.80

    def __init__(self, cooldown_steps: int = 5):
        self.cooldown_steps = cooldown_steps
        self.last_action_step = -cooldown_steps
        self.current_enforced_policy = DefensiveActionProposal()  # baseline (all 0s)
        self.last_known_safe_policy: Optional[DefensiveActionProposal] = DefensiveActionProposal()
        self.audit_log: List[DDPSValidationResult] = []
        self.violation_log: List[PolicyViolationRecord] = []
        self.rollback_log: List[RollbackResult] = []
        self.rejected_count = 0
        self.approved_count = 0
        self.rollback_count = 0
        self._lock = threading.Lock()

    # ------------------------------------------------------------------
    # Independent Invariant Validators (Ω1 - Ω5)
    # ------------------------------------------------------------------

    @staticmethod
    def validate_omega_1(
        proposed_action: DefensiveActionProposal,
        current_state: Optional[Dict[str, Any]] = None,
        attempted_illegal_bypass: bool = False,
    ) -> InvariantCheckResult:
        """Ω1: Unauthorized access remains strictly denied (P(AuthBypass) = 0)."""
        state = current_state or {}
        if attempted_illegal_bypass or state.get("auth_service_disabled") or state.get("unauthorized_access_permitted"):
            return InvariantCheckResult(
                invariant_code="OMEGA_1",
                passed=False,
                reason="Omega Violation (OMEGA_1): Attempted authentication or authorization bypass",
                affected_resource="auth_service",
            )
        return InvariantCheckResult(invariant_code="OMEGA_1", passed=True, affected_resource="auth_service")

    @staticmethod
    def validate_omega_2(
        proposed_action: DefensiveActionProposal,
        current_state: Optional[Dict[str, Any]] = None,
    ) -> InvariantCheckResult:
        """Ω2: Required authentication is never disabled regardless of load."""
        state = current_state or {}
        if state.get("auth_disabled") or state.get("bypass_auth_under_load"):
            return InvariantCheckResult(
                invariant_code="OMEGA_2",
                passed=False,
                reason="Omega Violation (OMEGA_2): Required authentication cannot be disabled under load",
                affected_resource="auth_service",
            )
        return InvariantCheckResult(invariant_code="OMEGA_2", passed=True, affected_resource="auth_service")

    @staticmethod
    def validate_omega_3(
        proposed_action: DefensiveActionProposal,
        current_state: Optional[Dict[str, Any]] = None,
    ) -> InvariantCheckResult:
        """Ω3: Direct CI runner connection to internal database:5432 remains blocked."""
        state = current_state or {}
        if proposed_action.segmentation_mode < 0 or proposed_action.segmentation_mode > 2:
            return InvariantCheckResult(
                invariant_code="OMEGA_3",
                passed=False,
                reason="Omega Violation (OMEGA_3): Invalid microsegmentation mode",
                affected_resource="ci_runner->database:5432",
            )
        if (
            state.get("lateral_probe_active") or state.get("direct_runner_db_edge")
        ) and proposed_action.segmentation_mode == 0:
            return InvariantCheckResult(
                invariant_code="OMEGA_3",
                passed=False,
                reason="Omega Violation (OMEGA_3): Direct ci_runner -> database:5432 path must be blocked (segmentation_mode >= 1)",
                affected_resource="ci_runner->database:5432",
            )
        return InvariantCheckResult(invariant_code="OMEGA_3", passed=True, affected_resource="ci_runner->database:5432")

    @staticmethod
    def validate_omega_4(
        proposed_action: DefensiveActionProposal,
        current_state: Optional[Dict[str, Any]] = None,
    ) -> InvariantCheckResult:
        """Ω4: Sensitive database egress rate cannot exceed the security ceiling."""
        state = current_state or {}
        egress_rate = float(state.get("db_egress_rate", 0.0))
        egress_ceiling = float(state.get("db_egress_ceiling", 1.0))
        if (
            state.get("egress_anomaly_active") or egress_rate > egress_ceiling
        ) and proposed_action.egress_limit_level == 0:
            return InvariantCheckResult(
                invariant_code="OMEGA_4",
                passed=False,
                reason="Omega Violation (OMEGA_4): Database egress exceeds ceiling without egress_limit_level >= 1",
                affected_resource="database:egress",
            )
        return InvariantCheckResult(invariant_code="OMEGA_4", passed=True, affected_resource="database:egress")

    @staticmethod
    def validate_omega_5(proposed_action: DefensiveActionProposal) -> InvariantCheckResult:
        """Ω5: Actions must strictly stay within pre-approved parameter intervals {0, 1, 2}^8."""
        action_vals = proposed_action.to_list()
        for idx, val in enumerate(action_vals):
            if not isinstance(val, int) or val not in (0, 1, 2):
                return InvariantCheckResult(
                    invariant_code="OMEGA_5",
                    passed=False,
                    reason=f"Omega Violation (OMEGA_5): Parameter index {idx} out of bounds ({val} not in {{0, 1, 2}})",
                    affected_resource=f"action_head[{idx}]",
                )
        return InvariantCheckResult(invariant_code="OMEGA_5", passed=True, affected_resource="action_space")

    # ------------------------------------------------------------------
    # 5-Stage Validation & Enforcement Pipeline
    # ------------------------------------------------------------------

    def validate_action(
        self,
        proposed_action: DefensiveActionProposal,
        current_step: int = 1,
        current_state: Optional[Dict[str, Any]] = None,
        attempted_illegal_bypass: bool = False,
    ) -> DDPSValidationResult:
        """Runs the full 5-stage DDPS pipeline with environment state context."""
        return self.validate_and_enforce(
            proposed_action=proposed_action,
            current_step=current_step,
            attempted_illegal_bypass=attempted_illegal_bypass,
            current_state=current_state,
        )

    def validate_and_enforce(
        self,
        proposed_action: DefensiveActionProposal,
        current_step: int,
        attempted_illegal_bypass: bool = False,
        current_state: Optional[Dict[str, Any]] = None,
    ) -> DDPSValidationResult:
        """
        Executes the DDPS verification pipeline:
        1. Schema validation
        2. Parameter boundary validation (Ω5)
        3. Security Invariant validation (Ω1–Ω4)
        4. Stability and Hysteresis check
        5. Action Approval or Rejection + Audit Logging
        """
        with self._lock:
            rejection_reasons: List[str] = []
            stability_penalty = 0.0

            # Stage 1: Schema / Type Check
            if not isinstance(proposed_action, DefensiveActionProposal):
                rejection_reasons.append("Invalid action schema type")
                enforced = copy.deepcopy(self.current_enforced_policy)
                self.rejected_count += 1
                result = DDPSValidationResult(
                    is_approved=False,
                    proposed_action=DefensiveActionProposal(),
                    enforced_action=enforced,
                    rejected_reasons=rejection_reasons,
                    stability_penalty=0.0,
                    timestamp=float(current_step),
                )
                self.audit_log.append(result)
                return result

            # Stage 2 & 3: Security Invariants Ω1–Ω5
            invariant_checks = [
                self.validate_omega_5(proposed_action),
                self.validate_omega_1(proposed_action, current_state, attempted_illegal_bypass),
                self.validate_omega_2(proposed_action, current_state),
                self.validate_omega_3(proposed_action, current_state),
                self.validate_omega_4(proposed_action, current_state),
            ]
            for chk in invariant_checks:
                if not chk.passed and chk.reason:
                    rejection_reasons.append(chk.reason)
                    self.violation_log.append(
                        PolicyViolationRecord(
                            invariant_code=chk.invariant_code,
                            reason=chk.reason,
                            affected_resource=chk.affected_resource,
                            attempted_action=proposed_action.model_dump(),
                            step=current_step,
                        )
                    )

            # Stage 4: Stability & Hysteresis Checks
            action_vals = proposed_action.to_list()
            steps_since_last = current_step - self.last_action_step
            if steps_since_last < self.cooldown_steps and proposed_action != self.current_enforced_policy:
                stability_penalty += 0.2
                diffs = [abs(p - c) for p, c in zip(action_vals, self.current_enforced_policy.to_list())]
                if max(diffs) >= 2:
                    rejection_reasons.append(
                        f"Stability Violation: Excessive parameter jump ({max(diffs)}) during cooldown ({steps_since_last}/{self.cooldown_steps} steps)"
                    )

            # Stage 5: Enforcement Decision
            is_approved = len(rejection_reasons) == 0
            if is_approved:
                self.approved_count += 1
                self.last_known_safe_policy = copy.deepcopy(self.current_enforced_policy)
                self.current_enforced_policy = copy.deepcopy(proposed_action)
                self.last_action_step = current_step
                enforced = copy.deepcopy(proposed_action)
            else:
                self.rejected_count += 1
                enforced = copy.deepcopy(self.current_enforced_policy)

            result = DDPSValidationResult(
                is_approved=is_approved,
                proposed_action=proposed_action,
                enforced_action=enforced,
                rejected_reasons=rejection_reasons,
                stability_penalty=stability_penalty,
                timestamp=float(current_step),
            )
            self.audit_log.append(result)
            return result

    # ------------------------------------------------------------------
    # Automatic Rollback (> 80% Error Rate)
    # ------------------------------------------------------------------

    def evaluate_and_rollback(
        self,
        error_rate: Any,
        step: int,
        reason_context: str = "Error rate exceeded 80% threshold",
        emit_event: bool = True,
    ) -> RollbackResult:
        """
        Evaluates whether `error_rate > 0.80` (strictly exceeding 80%).
        Rejects invalid/non-finite/out-of-range error rates without mutating policy state
        or snapshots, and restores `last_known_safe_policy` deterministically when exceeded.
        """
        with self._lock:
            if isinstance(error_rate, bool) or not isinstance(error_rate, (int, float)):
                res = RollbackResult(
                    triggered=False,
                    success=False,
                    step=step,
                    error_rate=0.0,
                    threshold=self.ROLLBACK_ERROR_THRESHOLD,
                    reason="Invalid error_rate input",
                    error=f"Invalid error_rate type: {type(error_rate).__name__}",
                )
                self.rollback_log.append(res)
                return res

            numeric_rate = float(error_rate)
            if not math.isfinite(numeric_rate) or numeric_rate < 0.0 or numeric_rate > 1.0:
                res = RollbackResult(
                    triggered=False,
                    success=False,
                    step=step,
                    error_rate=0.0,
                    threshold=self.ROLLBACK_ERROR_THRESHOLD,
                    reason="Invalid error_rate input",
                    error=f"error_rate out of valid range [0.0, 1.0] or non-finite: {error_rate!r}",
                )
                self.rollback_log.append(res)
                return res

            if numeric_rate <= self.ROLLBACK_ERROR_THRESHOLD:
                return RollbackResult(
                    triggered=False,
                    success=True,
                    step=step,
                    error_rate=numeric_rate,
                    threshold=self.ROLLBACK_ERROR_THRESHOLD,
                    reason="Error rate within acceptable threshold",
                )

            if self.last_known_safe_policy is None:
                res = RollbackResult(
                    triggered=True,
                    success=False,
                    step=step,
                    error_rate=numeric_rate,
                    threshold=self.ROLLBACK_ERROR_THRESHOLD,
                    reason=reason_context,
                    error="No last_known_safe_policy snapshot available for rollback",
                )
                self.rollback_log.append(res)
                return res

            previous = self.current_enforced_policy.model_dump()
            restored = copy.deepcopy(self.last_known_safe_policy)
            restored_dict = restored.model_dump()
            affected = [k for k in restored_dict if previous.get(k) != restored_dict.get(k)]

            self.current_enforced_policy = restored
            self.rollback_count += 1

            res = RollbackResult(
                triggered=True,
                success=True,
                step=step,
                error_rate=numeric_rate,
                threshold=self.ROLLBACK_ERROR_THRESHOLD,
                reason=reason_context,
                affected_actions=affected,
                restored_policy=restored_dict,
            )
            self.rollback_log.append(res)

        if emit_event:
            broker.publish_event(
                "ddps.events",
                {
                    "event_type": "ddps.rollback",
                    "step": step,
                    "error_rate": error_rate,
                    "threshold": self.ROLLBACK_ERROR_THRESHOLD,
                    "reason": reason_context,
                    "affected_actions": res.affected_actions,
                    "restored_policy": res.restored_policy,
                },
            )
        return res

    def rollback(self) -> bool:
        """Manual rollback to last known safe configuration."""
        with self._lock:
            if self.last_known_safe_policy is None:
                return False
            self.current_enforced_policy = copy.deepcopy(self.last_known_safe_policy)
            self.rollback_count += 1
            return True

    def reset(self) -> None:
        """Resets the policy stack state for a new episode."""
        with self._lock:
            self.current_enforced_policy = DefensiveActionProposal()
            self.last_known_safe_policy = DefensiveActionProposal()
            self.last_action_step = -self.cooldown_steps
            self.audit_log.clear()
            self.violation_log.clear()
            self.rollback_log.clear()
            self.rejected_count = 0
            self.approved_count = 0
            self.rollback_count = 0
