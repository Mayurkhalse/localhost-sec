"""
E2E Workflow B: Controlled Attack Execution.
Runs deterministic synthetic attack scenarios (black_sky & held_out_evaluation T1190/T1048),
collects telemetry, enforces DDPS, computes metrics, and persists results.
"""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.environments.network_defense_env import NetworkDefenseEnv
from backend.app.orchestrator.metrics_service import metrics_aggregator
from backend.app.orchestrator.persistence_service import RuntimePersistenceService
from backend.app.rl.ppo_agent import PPOAgent
from backend.db.postgres import Base
from backend.db.seed import seed_database


@pytest.mark.e2e
@pytest.mark.parametrize("scenario_name", ["black_sky", "held_out_evaluation"])
def test_controlled_attack_execution_to_metrics_and_persistence(scenario_name: str):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Session = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = Session()
    seed_database(db)

    try:
        env = NetworkDefenseEnv(environment_id="env_b_adaptive", scenario_name=scenario_name, max_steps=70, seed=42)
        agent = PPOAgent(obs_dim=14, num_actions=8, action_levels=3, seed=42)
        obs, _ = env.reset(seed=42)

        step_records = []
        latest_info = {}
        for step in range(1, 71):
            action, _, _ = agent.select_action(obs, deterministic=True)
            obs, reward, _, _, info = env.step(action)
            latest_info = info
            step_records.append({
                "step": step,
                "state_vector": [float(x) for x in obs],
                "proposed_action": action,
                "enforced_policy": info["enforced_policy"],
                "reward": reward,
                "is_approved": not info["rollback_triggered"],
                "violations": [],
            })

        assert env.attack_attempts > 0
        agg = metrics_aggregator.aggregate_episodes([{"rewards": {"env_b_adaptive": 10.0}, "attack_attempts": env.attack_attempts, "detected_attacks": env.detected_attacks, "blocked_attacks": env.blocked_attacks, "successful_attacks": env.successful_attacks}])
        assert agg["attack_attempts"] == env.attack_attempts

        svc = RuntimePersistenceService()
        outcome = svc.persist_episode_records_with_outcome(
            experiment_id=f"e2e-atk-{scenario_name}",
            environment_id="env_b_adaptive",
            scenario_name=scenario_name,
            step_records=step_records,
            final_metrics=latest_info["metrics"],
            db=db,
        )
        assert outcome.success is True
        assert outcome.persisted_counts["rl_actions"] == 70
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
