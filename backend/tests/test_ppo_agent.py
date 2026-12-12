"""
Unit Tests for PPOAgent.update(), Deterministic Evaluation, and Checkpointing (Task E).
"""

import math
import os
import tempfile

import numpy as np
import pytest
import torch

from backend.app.environments.network_defense_env import NetworkDefenseEnv
from backend.app.rl.ppo_agent import PPOAgent


def test_ppo_update_modifies_parameters_and_produces_finite_losses():
    torch.manual_seed(42)
    np.random.seed(42)
    agent = PPOAgent(obs_dim=14, num_actions=8, action_levels=3)
    env = NetworkDefenseEnv(scenario_name="black_sky", max_steps=20, seed=42)

    params_before = [p.clone().detach() for p in agent.policy.parameters()]
    obs, _ = env.reset()
    for _ in range(16):
        act, lp, val = agent.select_action(obs)
        next_obs, reward, term, trunc, _ = env.step(act)
        agent.record_transition(obs, act, lp, reward, term or trunc, val)
        obs = next_obs

    stats = agent.update(ppo_epochs=2, batch_size=8)
    assert "policy_loss" in stats and math.isfinite(stats["policy_loss"])
    assert "value_loss" in stats and math.isfinite(stats["value_loss"])
    assert "mean_entropy" in stats and math.isfinite(stats["mean_entropy"])

    params_after = list(agent.policy.parameters())
    assert any(not torch.equal(b, a) for b, a in zip(params_before, params_after))


def test_ppo_update_rejects_invalid_or_nan_batches():
    agent = PPOAgent(obs_dim=14, num_actions=8, action_levels=3)
    # Empty rollout returns {}
    assert agent.update() == {}

    # NaN state raises ValueError safely
    nan_obs = np.full(14, np.nan, dtype=np.float32)
    agent.record_transition(nan_obs, [0] * 8, -1.0, 0.5, False, 0.1)
    with pytest.raises(ValueError):
        agent.update()


def test_ppo_deterministic_eval_does_not_mutate_weights_and_checkpoint_roundtrip():
    torch.manual_seed(7)
    agent = PPOAgent(obs_dim=14, num_actions=8, action_levels=3)
    obs = np.ones(14, dtype=np.float32) * 0.4

    before = [p.clone().detach() for p in agent.policy.parameters()]
    a1, _, _ = agent.select_action(obs, deterministic=True)
    a2, _, _ = agent.select_action(obs, deterministic=True)
    after = list(agent.policy.parameters())

    assert a1 == a2
    assert all(torch.equal(b, a) for b, a in zip(before, after))

    with tempfile.TemporaryDirectory() as tmpdir:
        ckpt = os.path.join(tmpdir, "ppo_test.pt")
        agent.save_checkpoint(ckpt)
        loaded = PPOAgent(obs_dim=14, num_actions=8, action_levels=3)
        loaded.load_checkpoint(ckpt)
        a_loaded, _, _ = loaded.select_action(obs, deterministic=True)
        assert a_loaded == a1
