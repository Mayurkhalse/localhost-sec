"""
Unit & Regression Tests for CentralTrainingService Lifecycle & Worker Resilience (Task E2).
"""

import time
from unittest.mock import MagicMock, patch

import httpx

from backend.app.orchestrator.training_service import CentralTrainingService, TrainingState


def test_training_successful_completion_resets_state(tmp_path):
    svc = CentralTrainingService(checkpoint_path=str(tmp_path / "test_ppo.pt"))
    res = svc.start_training(
        experiment_id="exp-unit-ok",
        scenario_name="black_sky",
        max_episodes=1,
        steps_per_episode=5,
    )
    assert res["status"] == "started"

    # Wait for background thread to complete
    for _ in range(100):
        if not svc.is_running:
            break
        time.sleep(0.05)

    status = svc.get_status()
    assert status["is_running"] is False
    assert status["state"] == TrainingState.COMPLETED.value
    assert status["last_outcome"] == "completed"
    assert status["last_error"] is None
    assert len(svc.get_experiment("exp-unit-ok")["episodes"]) == 1


def test_training_rejects_start_when_already_running_and_handles_idle_stop():
    svc = CentralTrainingService()
    # Stopping idle job is safe
    idle_stop = svc.stop_training()
    assert idle_stop["status"] == "idle"
    assert idle_stop["state"] == TrainingState.IDLE.value

    res1 = svc.start_training(experiment_id="exp-dup", max_episodes=2, steps_per_episode=20)
    assert res1["status"] == "started"
    res2 = svc.start_training(experiment_id="exp-dup-2", max_episodes=1, steps_per_episode=10)
    assert res2["status"] == "already_running"

    stop_res = svc.stop_training(wait_timeout=3.0)
    assert stop_res["status"] == "stopped"
    assert svc.is_running is False
    assert svc.state == TrainingState.IDLE
    assert svc.last_outcome == "stopped"


def test_worker_exception_resets_is_running_and_cleans_up_workers():
    svc = CentralTrainingService(max_worker_retries=1, worker_timeout_seconds=0.2)

    mock_worker = MagicMock()
    mock_worker.reset.side_effect = RuntimeError("Worker crashed")

    with patch("backend.app.orchestrator.training_service.RemoteWorkerEnv", return_value=mock_worker):
        res = svc.start_training(
            experiment_id="exp-worker-fail",
            max_episodes=1,
            steps_per_episode=5,
            worker_urls={"env_a_baseline": "http://localhost:9991", "env_b_adaptive": "http://localhost:9992"},
        )
        assert res["status"] == "started"

        for _ in range(100):
            if not svc.is_running:
                break
            time.sleep(0.05)

    assert svc.is_running is False
    assert svc.state == TrainingState.FAILED
    assert svc.last_outcome == "failed"
    assert svc.last_error is not None and "Worker crashed" in svc.last_error
    assert svc.remote_workers == {}
    assert mock_worker.close.called


def test_worker_timeout_retries_bounded_and_fails_cleanly():
    svc = CentralTrainingService(max_worker_retries=1, worker_timeout_seconds=0.1)

    mock_worker = MagicMock()
    mock_worker.reset.side_effect = httpx.TimeoutException("Read timed out")

    with patch("backend.app.orchestrator.training_service.RemoteWorkerEnv", return_value=mock_worker):
        svc.start_training(
            experiment_id="exp-timeout",
            max_episodes=1,
            steps_per_episode=5,
            worker_urls={"env_a_baseline": "http://localhost:9993"},
        )
        for _ in range(100):
            if not svc.is_running:
                break
            time.sleep(0.05)

    assert svc.is_running is False
    assert svc.state == TrainingState.FAILED
    assert mock_worker.reset.call_count == 2  # 1 initial + 1 retry
    assert svc.worker_health["env_a_baseline"]["healthy"] is False
    assert mock_worker.close.called


def test_invalid_pause_resume_transitions_rejected():
    svc = CentralTrainingService()
    pause_idle = svc.pause_training()
    assert pause_idle["status"] == "ignored"
    resume_idle = svc.resume_training()
    assert resume_idle["status"] == "ignored"
