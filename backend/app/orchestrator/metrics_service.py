"""
Shared Metrics Aggregation Service.
Computes real, non-fabricated metrics from actual simulation runs, episode logs,
and PostgreSQL telemetry/observation/detection/approval records.
"""

import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from backend.db.models import (
    ActionApproval,
    EvaluationResult,
    SecurityObservation,
    SimulationRun,
    TechniqueDetection,
    TelemetryMetric,
)


class MetricsAggregationService:
    """Single source of truth for aggregating experiment and simulation metrics."""

    @staticmethod
    def aggregate_episodes(episodes: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Aggregates metrics from a list of recorded training episode dicts.
        Unavailable metrics are returned as None rather than fabricated.
        """
        total_episodes = len(episodes)
        if total_episodes == 0:
            return {
                "total_episodes": 0,
                "completed_episodes": 0,
                "failed_episodes": 0,
                "average_episode_reward": None,
                "cumulative_reward": None,
                "average_episode_duration_seconds": None,
                "attack_attempts": 0,
                "detected_attacks": 0,
                "blocked_attacks": 0,
                "successful_attacks": 0,
                "detection_rate": None,
                "mitigation_rate": None,
                "false_positive_rate": None,
                "average_response_time_ms": None,
                "policy_actions_executed": 0,
                "policy_actions_rejected": 0,
                "resource_utilization": None,
                "benchmark_summary": {},
            }

        completed = [ep for ep in episodes if ep.get("status", "completed") == "completed"]
        failed = [ep for ep in episodes if ep.get("status") == "failed"]

        # Reward aggregation across adaptive/all workers per episode
        episode_reward_totals: List[float] = []
        durations: List[float] = []
        attack_attempts = 0
        detected_attacks = 0
        blocked_attacks = 0
        successful_attacks = 0
        policy_actions_executed = 0
        policy_actions_rejected = 0

        for ep in completed:
            rewards_map = ep.get("rewards", {})
            if isinstance(rewards_map, dict) and rewards_map:
                if "env_b_adaptive" in rewards_map:
                    episode_reward_totals.append(float(rewards_map["env_b_adaptive"]))
                else:
                    episode_reward_totals.append(sum(float(v) for v in rewards_map.values()) / len(rewards_map))

            if ep.get("duration_seconds") is not None:
                durations.append(float(ep["duration_seconds"]))

            attack_attempts += int(ep.get("attack_attempts", 0))
            detected_attacks += int(ep.get("detected_attacks", 0))
            blocked_attacks += int(ep.get("blocked_attacks", 0))
            successful_attacks += int(ep.get("successful_attacks", 0))

            worker_metrics = ep.get("worker_metrics", {})
            b_metrics = worker_metrics.get("env_b_adaptive", {})
            if b_metrics:
                policy_actions_executed += int(b_metrics.get("policy_churn_count", 0))
                policy_actions_rejected += int(b_metrics.get("security_invariant_violations", 0))

        cumulative_reward = round(sum(episode_reward_totals), 4) if episode_reward_totals else None
        average_episode_reward = (
            round(sum(episode_reward_totals) / len(episode_reward_totals), 4) if episode_reward_totals else None
        )
        avg_duration = round(sum(durations) / len(durations), 4) if durations else None

        detection_rate = round(detected_attacks / attack_attempts, 4) if attack_attempts > 0 else None
        mitigation_rate = round(blocked_attacks / attack_attempts, 4) if attack_attempts > 0 else None

        # False positive rate derived from adaptive legitimate request drops if available
        false_positive_rate: Optional[float] = None
        benchmark_summary: Dict[str, Any] = {}
        latest_ep = completed[-1] if completed else None
        if latest_ep and isinstance(latest_ep.get("worker_metrics"), dict):
            for env_id, wm in latest_ep["worker_metrics"].items():
                avail = wm.get("effective_availability_pct")
                mttc = wm.get("mean_time_to_containment_s")
                benchmark_summary[env_id] = {
                    "availability": f"{avail:.1f}%" if avail is not None else None,
                    "effective_availability_pct": round(float(avail), 2) if avail is not None else None,
                    "blast_radius": round(float(wm["blast_radius_factor"]), 4)
                    if wm.get("blast_radius_factor") is not None
                    else None,
                    "mttc": f"{mttc:.1f}s" if mttc is not None else None,
                    "resilience_degradation_index": round(float(wm["resilience_degradation_index"]), 4)
                    if wm.get("resilience_degradation_index") is not None
                    else None,
                }

            b_latest = latest_ep["worker_metrics"].get("env_b_adaptive", {})
            total_req = int(b_latest.get("total_legitimate_requests", 0))
            succ_req = int(b_latest.get("successful_legitimate_requests", 0))
            if total_req > 0 and attack_attempts == 0:
                false_positive_rate = round(max(0.0, (total_req - succ_req) / total_req), 4)

        return {
            "total_episodes": total_episodes,
            "completed_episodes": len(completed),
            "failed_episodes": len(failed),
            "average_episode_reward": average_episode_reward,
            "cumulative_reward": cumulative_reward,
            "average_episode_duration_seconds": avg_duration,
            "attack_attempts": attack_attempts,
            "detected_attacks": detected_attacks,
            "blocked_attacks": blocked_attacks,
            "successful_attacks": successful_attacks,
            "detection_rate": detection_rate,
            "mitigation_rate": mitigation_rate,
            "false_positive_rate": false_positive_rate,
            "average_response_time_ms": None,
            "policy_actions_executed": policy_actions_executed,
            "policy_actions_rejected": policy_actions_rejected,
            "resource_utilization": None,
            "benchmark_summary": benchmark_summary,
        }

    @staticmethod
    def aggregate_simulation_from_db(
        db: Session,
        run_id: uuid.UUID,
        blast_radius_fraction: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Aggregates real metrics for a SimulationRun from PostgreSQL records.
        Never fabricates numbers when telemetry/detections/approvals are absent.
        """
        sim_run = db.query(SimulationRun).filter_by(run_id=run_id).first()
        if not sim_run:
            return {}

        telemetry_rows = db.query(TelemetryMetric).filter_by(run_id=run_id).all()
        observations = db.query(SecurityObservation).filter_by(run_id=run_id).all()
        detections = db.query(TechniqueDetection).filter_by(run_id=run_id).all()
        approvals = db.query(ActionApproval).filter_by(run_id=run_id).all()
        existing_eval = db.query(EvaluationResult).filter_by(run_id=run_id).first()

        duration_s: Optional[float] = None
        if sim_run.started_at and sim_run.ended_at:
            duration_s = round((sim_run.ended_at - sim_run.started_at).total_seconds(), 4)

        avg_cpu: Optional[float] = None
        avg_mem: Optional[float] = None
        avg_latency_ms: Optional[float] = None
        legit_success_rate: Optional[float] = None

        if telemetry_rows:
            avg_cpu = round(sum(float(r.cpu_pct) for r in telemetry_rows) / len(telemetry_rows), 2)
            avg_mem = round(sum(float(r.memory_pct) for r in telemetry_rows) / len(telemetry_rows), 2)
            avg_latency_ms = round(sum(float(r.auth_latency_ms) for r in telemetry_rows) / len(telemetry_rows), 2)
            avg_err_pct = sum(float(r.error_rate_pct) for r in telemetry_rows) / len(telemetry_rows)
            legit_success_rate = round(max(0.0, min(1.0, 1.0 - (avg_err_pct / 100.0))), 4)

        approved_actions = sum(1 for a in approvals if a.ddps_decision == "approved")
        rejected_actions = sum(1 for a in approvals if a.ddps_decision == "rejected")

        attack_attempts = len(observations)
        detected_attacks = len(detections)
        blocked_attacks = approved_actions if (attack_attempts > 0 and approved_actions > 0) else 0
        successful_attacks = max(0, attack_attempts - blocked_attacks) if attack_attempts > 0 else 0

        detection_rate = round(min(1.0, detected_attacks / attack_attempts), 4) if attack_attempts > 0 else None
        mitigation_rate = round(min(1.0, blocked_attacks / attack_attempts), 4) if attack_attempts > 0 else None

        ground_truth_matched = any(d.inferred_technique_id == sim_run.ground_truth_technique_id for d in detections)

        final_blast = (
            blast_radius_fraction
            if blast_radius_fraction is not None
            else (
                float(existing_eval.blast_radius_fraction)
                if (existing_eval and existing_eval.blast_radius_fraction is not None)
                else None
            )
        )

        return {
            "run_id": str(sim_run.run_id),
            "environment_id": sim_run.environment_id,
            "scenario_id": sim_run.scenario_id,
            "status": sim_run.status,
            "duration_seconds": duration_s,
            "attack_attempts": attack_attempts,
            "detected_attacks": detected_attacks,
            "blocked_attacks": blocked_attacks,
            "successful_attacks": successful_attacks,
            "detection_rate": detection_rate,
            "mitigation_rate": mitigation_rate,
            "false_positive_rate": float(existing_eval.false_positive_rate)
            if (existing_eval and existing_eval.false_positive_rate is not None)
            else None,
            "average_response_time_ms": avg_latency_ms,
            "legitimate_success_rate": legit_success_rate,
            "blast_radius_fraction": round(float(final_blast), 4) if final_blast is not None else None,
            "ground_truth_matched": ground_truth_matched,
            "policy_actions_executed": approved_actions,
            "policy_actions_rejected": rejected_actions,
            "resource_utilization": {
                "avg_cpu_pct": avg_cpu,
                "avg_memory_pct": avg_mem,
            }
            if telemetry_rows
            else None,
            "observations_count": attack_attempts,
            "detections_count": detected_attacks,
        }


metrics_aggregator = MetricsAggregationService()
