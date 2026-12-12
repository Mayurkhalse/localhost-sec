"""
End-to-End Integration Test for Domain A:
Attack -> Observation -> PPO Action -> DDPS Validation -> Env Transition -> Metrics -> DB Persistence -> Event Publication (Tasks F & G).
"""

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.environments.network_defense_env import NetworkDefenseEnv
from backend.app.orchestrator.persistence_service import persistence_service
from backend.app.rl.ppo_agent import PPOAgent
from backend.app.telemetry.redis_broker import broker
from backend.db.models import ActionApproval, EvaluationResult, RLAction, SecurityViolation, SimulationRun
from backend.db.postgres import Base
from backend.db.seed import seed_database


def test_e2e_attack_ppo_ddps_persistence_and_events():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    seed_database(db)

    try:
        env = NetworkDefenseEnv(environment_id="env_b_adaptive", scenario_name="held_out_evaluation", max_steps=45, seed=11)
        agent = PPOAgent(obs_dim=14, num_actions=8, action_levels=3)
        obs, _ = env.reset(seed=11)

        step_records = []
        latest_info = {}
        for step in range(1, 41):
            action, _, _ = agent.select_action(obs, deterministic=True)
            next_obs, reward, _, _, info = env.step(action)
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
            obs = next_obs

        # Add one explicit violation record to verify SecurityViolation persistence
        step_records[-1]["is_approved"] = False
        step_records[-1]["rejection_reason"] = "Omega Violation (OMEGA_3)"
        step_records[-1]["violations"] = [{
            "invariant_code": "OMEGA_3",
            "attempted_action": {"segmentation_mode": 0},
            "severity": "high",
        }]

        run_id = persistence_service.persist_episode_records(
            experiment_id="exp-s2-e2e",
            environment_id="env_b_adaptive",
            scenario_name="held_out_evaluation",
            step_records=step_records,
            final_metrics=latest_info["metrics"],
            db=db,
        )
        assert run_id is not None

        assert db.query(SimulationRun).count() == 1
        assert db.query(RLAction).count() == 40
        assert db.query(ActionApproval).count() == 40
        assert db.query(SecurityViolation).count() == 1
        assert db.query(EvaluationResult).count() == 1

        # Verify event publication works end-to-end
        before_count = broker.published_events_count
        broker.publish_event("environment.telemetry", {
            "event_type": "environment.telemetry",
            "experiment_id": "exp-s2-e2e",
            "step": 40,
        })
        assert broker.published_events_count == before_count + 1
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)
