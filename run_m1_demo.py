"""
Milestone M1 / Domain A Demonstration Runner: Real PPO Training & Evaluation.
Trains a Shared PPOAgent across the 4 parallel environments and evaluates
Baseline vs. Trained PPO Adaptive vs. Hardened without hardcoded action overrides.
"""

import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from backend.app.environments.vector_manager import ParallelEnvironmentManager
from backend.app.gemma.service import GemmaReasoningService
from backend.app.rl.ppo_agent import PPOAgent


def run_m1_demonstration(train_episodes: int = 4, steps_per_episode: int = 100):
    print("=" * 80)
    print("  localhost (BASTION X) — Domain A Real PPO Training & Evaluation")
    print("=" * 80)

    manager = ParallelEnvironmentManager(scenario_name="black_sky", max_steps=steps_per_episode, base_seed=42)
    agent = PPOAgent(obs_dim=14, num_actions=8, action_levels=3)

    # 1. Training Phase using actual PPOAgent inference + GAE updates
    print(f"[*] Training Shared PPOAgent for {train_episodes} episodes ({steps_per_episode} steps/ep)...")
    for ep in range(1, train_episodes + 1):
        obs_dict, _ = manager.reset(seed=42 + ep)
        for _ in range(steps_per_episode):
            actions_dict = {}
            transitions = {}
            for env_id, obs in obs_dict.items():
                action, log_prob, val = agent.select_action(obs, deterministic=False)
                actions_dict[env_id] = action
                transitions[env_id] = (obs, action, log_prob, val)

            next_obs, rewards, dones, _ = manager.step(actions_dict)
            for env_id in ("env_b_adaptive", "env_d_experimental"):
                o, a, lp, v = transitions[env_id]
                agent.record_transition(o, a, lp, rewards[env_id], dones[env_id], v)
            obs_dict = next_obs

        stats = agent.update(ppo_epochs=4, batch_size=32)
        print(f"    Episode {ep}/{train_episodes} | policy_loss={stats.get('policy_loss', 0.0):.4f} value_loss={stats.get('value_loss', 0.0):.4f}")

    # 2. Deterministic Evaluation Phase (no hardcoded action overrides)
    print("\n[*] Evaluating Trained PPOAgent deterministically on Black Sky...")
    t0 = time.monotonic()
    obs_dict, _ = manager.reset(seed=100)
    eval_rewards = {env_id: 0.0 for env_id in ParallelEnvironmentManager.ENV_IDS}

    for _ in range(steps_per_episode):
        actions_dict = {}
        for env_id, obs in obs_dict.items():
            action, _, _ = agent.select_action(obs, deterministic=True)
            actions_dict[env_id] = action
        obs_dict, rewards, _, _ = manager.step(actions_dict)
        for env_id, r in rewards.items():
            eval_rewards[env_id] += r

    eval_duration = time.monotonic() - t0
    final_metrics = manager.get_summary_metrics()

    print(f"\n{'Environment Profile':<22} | {'Avail %':<10} | {'Blast':<8} | {'Reward':<8} | {'Rollbacks':<9}")
    print("-" * 70)
    for env_id in ParallelEnvironmentManager.ENV_IDS:
        m = final_metrics[env_id]
        rb = manager.environments[env_id].ddps.rollback_count
        print(f"{env_id:<22} | {m['effective_availability_pct']:>8.1f}% | {m['blast_radius_factor']:>8.2f} | {eval_rewards[env_id]:>8.2f} | {rb:>9}")
    print(f"Evaluation completed in {eval_duration:.2f}s.")

    # Save to s2_ppo_policy.pt (preserving existing m1_ppo_policy.pt)
    ckpt_path = os.path.join("models", "checkpoints", "s2_ppo_policy.pt")
    agent.save_checkpoint(ckpt_path)
    print(f"[+] Trained Sprint 02 checkpoint saved to: {ckpt_path}")

    gemma = GemmaReasoningService()
    rep_b = gemma.analyze_incident_and_defense(
        environment_id="env_b_adaptive",
        metrics=final_metrics["env_b_adaptive"],
        active_incidents=["T1499", "T1110", "T1059", "T1046"],
        enforced_policy=manager.environments["env_b_adaptive"].ddps.current_enforced_policy.model_dump(),
        ddps_rejected_count=manager.environments["env_b_adaptive"].ddps.rejected_count,
    )
    print(f"\n[Domain C Summary] {rep_b.incident_summary}")


if __name__ == "__main__":
    run_m1_demonstration()
