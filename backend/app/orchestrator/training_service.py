"""
Central Training Service & Background Orchestrator.
Executes the Shared PPO training loop across 4 environments without blocking FastAPI,
enforcing a strict training state machine, guaranteed cleanup, and worker resilience.
"""

import logging
import os
import threading
import time
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from backend.app.environments.remote_worker_adapter import RemoteWorkerEnv
from backend.app.environments.vector_manager import ParallelEnvironmentManager
from backend.app.orchestrator.persistence_service import persistence_service
from backend.app.rl.ppo_agent import PPOAgent
from backend.app.telemetry.redis_broker import broker

logger = logging.getLogger("localhost.trainer")


class TrainingState(str, Enum):
    IDLE = "IDLE"
    STARTING = "STARTING"
    RUNNING = "RUNNING"
    PAUSING = "PAUSING"
    PAUSED = "PAUSED"
    STOPPING = "STOPPING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


VALID_TRAINING_TRANSITIONS: Dict[TrainingState, set[TrainingState]] = {
    TrainingState.IDLE: {TrainingState.STARTING},
    TrainingState.COMPLETED: {TrainingState.STARTING, TrainingState.IDLE},
    TrainingState.FAILED: {TrainingState.STARTING, TrainingState.IDLE},
    TrainingState.STARTING: {TrainingState.RUNNING, TrainingState.STOPPING, TrainingState.FAILED},
    TrainingState.RUNNING: {
        TrainingState.PAUSING,
        TrainingState.STOPPING,
        TrainingState.COMPLETED,
        TrainingState.FAILED,
    },
    TrainingState.PAUSING: {TrainingState.PAUSED, TrainingState.STOPPING, TrainingState.FAILED},
    TrainingState.PAUSED: {TrainingState.RUNNING, TrainingState.STOPPING, TrainingState.FAILED},
    TrainingState.STOPPING: {TrainingState.IDLE, TrainingState.FAILED},
}


class CentralTrainingService:
    """
    Central PPO Trainer coordinating 4 isolated simulation workers.
    Runs asynchronously in a background thread with guaranteed cleanup.
    """

    def __init__(
        self,
        max_worker_retries: int = 2,
        worker_timeout_seconds: float = 5.0,
        checkpoint_path: Optional[str] = "models/checkpoints/s2_ppo_policy.pt",
    ):
        self.agent = PPOAgent(obs_dim=14, num_actions=8, action_levels=3)
        self.checkpoint_path = checkpoint_path
        self.manager: Optional[ParallelEnvironmentManager] = None
        self.remote_workers: Dict[str, RemoteWorkerEnv] = {}

        self.state: TrainingState = TrainingState.IDLE
        self.is_running: bool = False
        self.is_paused: bool = False
        self.current_step: int = 0
        self.current_episode: int = 0
        self.total_timesteps: int = 0
        self.active_experiment_id: str = "exp-default"
        self.worker_mode: str = "in_process"
        self.last_error: Optional[str] = None
        self.last_outcome: Optional[str] = None
        self.worker_health: Dict[str, Dict[str, Any]] = {}
        self.max_worker_retries = max_worker_retries
        self.worker_timeout_seconds = worker_timeout_seconds

        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

        # Metrics & experiment records for real aggregation
        self.metrics_history: List[Dict[str, Any]] = []
        self.experiments: Dict[str, Dict[str, Any]] = {}

    def _transition(self, target: TrainingState) -> bool:
        """Validates and performs a state transition (must be called under self._lock or safely)."""
        if self.state == target:
            return True
        allowed = VALID_TRAINING_TRANSITIONS.get(self.state, set())
        if target not in allowed:
            logger.warning("Invalid training state transition: %s -> %s", self.state.value, target.value)
            return False
        self.state = target
        return True

    def start_training(
        self,
        experiment_id: str = "exp-001",
        scenario_name: str = "black_sky",
        max_episodes: int = 5,
        steps_per_episode: int = 100,
        worker_urls: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Starts asynchronous training loop in background."""
        with self._lock:
            if (
                self.state
                in (
                    TrainingState.STARTING,
                    TrainingState.RUNNING,
                    TrainingState.PAUSING,
                    TrainingState.PAUSED,
                    TrainingState.STOPPING,
                )
                or self.is_running
            ):
                return {
                    "status": "already_running",
                    "state": self.state.value,
                    "experiment_id": self.active_experiment_id,
                }

            self._transition(TrainingState.STARTING)
            self.active_experiment_id = experiment_id
            self.is_running = True
            self.is_paused = False
            self.current_episode = 0
            self.current_step = 0
            self.last_error = None
            self.last_outcome = None
            self.worker_health = {}
            self._stop_event.clear()

            now_iso = datetime.now(timezone.utc).isoformat()
            self.experiments[experiment_id] = {
                "experiment_id": experiment_id,
                "scenario_name": scenario_name,
                "status": TrainingState.STARTING.value,
                "started_at": now_iso,
                "ended_at": None,
                "max_episodes": max_episodes,
                "steps_per_episode": steps_per_episode,
                "episodes": [],
                "error": None,
            }

            try:
                if worker_urls and len(worker_urls) > 0:
                    self.worker_mode = "docker_remote"
                    self.remote_workers = {
                        env_id: RemoteWorkerEnv(
                            url,
                            env_id,
                            timeout_seconds=self.worker_timeout_seconds,
                        )
                        for env_id, url in worker_urls.items()
                    }
                    for env_id in self.remote_workers:
                        self.worker_health[env_id] = {"healthy": True, "failures": 0, "last_error": None}
                else:
                    self.worker_mode = "in_process"
                    self.manager = ParallelEnvironmentManager(
                        scenario_name=scenario_name,
                        max_steps=steps_per_episode,
                    )
                    for env_id in ParallelEnvironmentManager.ENV_IDS:
                        self.worker_health[env_id] = {"healthy": True, "failures": 0, "last_error": None}

                self._thread = threading.Thread(
                    target=self._training_loop,
                    args=(experiment_id, max_episodes, steps_per_episode),
                    daemon=True,
                )
                self._thread.start()
            except Exception as exc:
                self.last_error = str(exc)
                self.last_outcome = "failed"
                self.is_running = False
                self._transition(TrainingState.FAILED)
                self.experiments[experiment_id]["status"] = TrainingState.FAILED.value
                self.experiments[experiment_id]["error"] = str(exc)
                self.experiments[experiment_id]["ended_at"] = datetime.now(timezone.utc).isoformat()
                self._cleanup_workers_locked()
                return {
                    "status": "failed",
                    "state": self.state.value,
                    "experiment_id": experiment_id,
                    "error": str(exc),
                }

            return {
                "status": "started",
                "state": self.state.value,
                "experiment_id": self.active_experiment_id,
                "worker_mode": self.worker_mode,
                "max_episodes": max_episodes,
            }

    def pause_training(self) -> Dict[str, Any]:
        with self._lock:
            if self.state != TrainingState.RUNNING:
                return {
                    "status": "ignored",
                    "state": self.state.value,
                    "experiment_id": self.active_experiment_id,
                    "reason": f"Cannot pause from state {self.state.value}",
                }
            self._transition(TrainingState.PAUSING)
            self.is_paused = True
            self._transition(TrainingState.PAUSED)
            broker.publish_event(
                "training.events",
                {
                    "event_type": "training_paused",
                    "experiment_id": self.active_experiment_id,
                    "episode": self.current_episode,
                    "step": self.current_step,
                },
            )
            return {"status": "paused", "state": self.state.value, "experiment_id": self.active_experiment_id}

    def resume_training(self) -> Dict[str, Any]:
        with self._lock:
            if self.state != TrainingState.PAUSED:
                return {
                    "status": "ignored",
                    "state": self.state.value,
                    "experiment_id": self.active_experiment_id,
                    "reason": f"Cannot resume from state {self.state.value}",
                }
            self.is_paused = False
            self._transition(TrainingState.RUNNING)
            broker.publish_event(
                "training.events",
                {
                    "event_type": "training_resumed",
                    "experiment_id": self.active_experiment_id,
                    "episode": self.current_episode,
                    "step": self.current_step,
                },
            )
            return {"status": "resumed", "state": self.state.value, "experiment_id": self.active_experiment_id}

    def stop_training(self, wait_timeout: float = 2.0) -> Dict[str, Any]:
        thread_to_join: Optional[threading.Thread] = None
        with self._lock:
            if (
                self.state in (TrainingState.IDLE, TrainingState.COMPLETED, TrainingState.FAILED)
                and not self.is_running
            ):
                return {
                    "status": "idle",
                    "state": self.state.value,
                    "experiment_id": self.active_experiment_id,
                }
            self._transition(TrainingState.STOPPING)
            self._stop_event.set()
            self.is_paused = False
            thread_to_join = self._thread

        if thread_to_join and thread_to_join.is_alive() and threading.current_thread() is not thread_to_join:
            thread_to_join.join(timeout=wait_timeout)

        return {
            "status": "stopped",
            "state": self.state.value,
            "experiment_id": self.active_experiment_id,
        }

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "experiment_id": self.active_experiment_id,
                "state": self.state.value,
                "is_running": self.is_running,
                "is_paused": self.is_paused,
                "worker_mode": self.worker_mode,
                "current_episode": self.current_episode,
                "current_step": self.current_step,
                "total_timesteps": self.total_timesteps,
                "last_error": self.last_error,
                "last_outcome": self.last_outcome,
                "worker_health": self.worker_health,
                "checkpoint_available": os.path.exists("models/checkpoints/m1_ppo_policy.pt"),
            }

    def get_metrics(self) -> List[Dict[str, Any]]:
        return list(self.metrics_history)

    def get_experiment(self, experiment_id: str) -> Optional[Dict[str, Any]]:
        return self.experiments.get(experiment_id)

    def _cleanup_workers_locked(self) -> None:
        """Closes all remote worker HTTP clients safely."""
        for env_id, worker in list(self.remote_workers.items()):
            try:
                worker.close()
            except Exception as exc:
                logger.debug("Error closing remote worker %s: %s", env_id, exc)
        self.remote_workers.clear()

    def _call_remote_with_retry(self, env_id: str, fn: Any, *args: Any) -> Any:
        """Executes a remote worker call with bounded retries; marks worker unhealthy on failure."""
        last_exc: Optional[Exception] = None
        for attempt in range(self.max_worker_retries + 1):
            if self._stop_event.is_set():
                raise InterruptedError(f"Training cancelled during worker call on {env_id}")
            try:
                result = fn(*args)
                self.worker_health[env_id] = {"healthy": True, "failures": 0, "last_error": None}
                return result
            except Exception as exc:
                last_exc = exc
                prev_failures = self.worker_health.get(env_id, {}).get("failures", 0)
                self.worker_health[env_id] = {
                    "healthy": False,
                    "failures": prev_failures + 1,
                    "last_error": str(exc),
                }
                if attempt < self.max_worker_retries:
                    time.sleep(0.05 * (attempt + 1))

        broker.publish_event(
            "training.events",
            {
                "event_type": "worker_failed",
                "experiment_id": self.active_experiment_id,
                "environment_id": env_id,
                "error": str(last_exc),
            },
        )
        raise RuntimeError(
            f"Worker '{env_id}' failed after {self.max_worker_retries + 1} attempts: {last_exc}"
        ) from last_exc

    def _step_workers(
        self, actions_dict: Dict[str, Any]
    ) -> Tuple[Dict[str, Any], Dict[str, float], Dict[str, bool], Dict[str, Dict[str, Any]]]:
        if self.worker_mode == "docker_remote":
            next_obs_dict: Dict[str, Any] = {}
            reward_dict: Dict[str, float] = {}
            done_dict: Dict[str, bool] = {}
            info_dict: Dict[str, Dict[str, Any]] = {}
            for env_id, w in self.remote_workers.items():
                o, r, term, trunc, inf = self._call_remote_with_retry(env_id, w.step, actions_dict[env_id])
                next_obs_dict[env_id] = o
                reward_dict[env_id] = r
                done_dict[env_id] = term or trunc
                info_dict[env_id] = inf
            return next_obs_dict, reward_dict, done_dict, info_dict

        assert self.manager is not None
        return self.manager.step(actions_dict)

    def _reset_workers(self) -> Dict[str, Any]:
        if self.worker_mode == "docker_remote":
            obs_dict: Dict[str, Any] = {}
            for env_id, w in self.remote_workers.items():
                obs, _ = self._call_remote_with_retry(env_id, w.reset)
                obs_dict[env_id] = obs
            return obs_dict

        assert self.manager is not None
        obs_dict, _ = self.manager.reset()
        return obs_dict

    def _training_loop(self, experiment_id: str, max_episodes: int, steps_per_episode: int) -> None:
        logger.info(
            "Central PPO training loop started: exp=%s episodes=%d mode=%s",
            experiment_id,
            max_episodes,
            self.worker_mode,
        )
        cancelled = False
        failure_error: Optional[str] = None

        try:
            with self._lock:
                if self.state == TrainingState.STARTING:
                    self._transition(TrainingState.RUNNING)
                self.experiments[experiment_id]["status"] = TrainingState.RUNNING.value

            broker.publish_event(
                "training.events",
                {
                    "event_type": "training_started",
                    "experiment_id": experiment_id,
                    "worker_mode": self.worker_mode,
                    "max_episodes": max_episodes,
                    "steps_per_episode": steps_per_episode,
                },
            )

            for ep in range(1, max_episodes + 1):
                if self._stop_event.is_set():
                    cancelled = True
                    break

                ep_start = time.monotonic()
                self.current_episode = ep
                self.current_step = 0

                obs_dict = self._reset_workers()
                episode_rewards = {env_id: 0.0 for env_id in obs_dict}
                latest_infos: Dict[str, Dict[str, Any]] = {}
                ep_step_records: List[Dict[str, Any]] = []

                for step in range(1, steps_per_episode + 1):
                    if self._stop_event.is_set():
                        cancelled = True
                        break

                    while self.is_paused and not self._stop_event.is_set():
                        time.sleep(0.05)

                    if self._stop_event.is_set():
                        cancelled = True
                        break

                    self.current_step = step
                    self.total_timesteps += 1

                    actions_dict: Dict[str, Any] = {}
                    transition_data: Dict[str, Tuple[Any, Any, float, float]] = {}

                    for env_id, obs in obs_dict.items():
                        action, log_prob, val = self.agent.select_action(obs)
                        actions_dict[env_id] = action
                        transition_data[env_id] = (obs, action, log_prob, val)

                    next_obs_dict, reward_dict, done_dict, info_dict = self._step_workers(actions_dict)
                    latest_infos = info_dict

                    for env_id in ("env_b_adaptive", "env_d_experimental"):
                        if env_id in transition_data:
                            obs, act, lp, val = transition_data[env_id]
                            self.agent.record_transition(obs, act, lp, reward_dict[env_id], done_dict[env_id], val)

                    for env_id, r in reward_dict.items():
                        episode_rewards[env_id] += r

                    # Record step decision for runtime DB persistence
                    b_info = info_dict.get("env_b_adaptive", {})
                    if "env_b_adaptive" in transition_data:
                        ep_step_records.append(
                            {
                                "step": step,
                                "state_vector": [float(x) for x in transition_data["env_b_adaptive"][0]],
                                "proposed_action": list(actions_dict.get("env_b_adaptive", [])),
                                "enforced_policy": b_info.get("enforced_policy", {}),
                                "reward": float(reward_dict.get("env_b_adaptive", 0.0)),
                                "is_approved": not bool(b_info.get("rollback_triggered", False)),
                            }
                        )

                    obs_dict = next_obs_dict

                    telemetry_payload = {
                        "event_type": "environment.telemetry",
                        "experiment_id": experiment_id,
                        "episode": ep,
                        "step": step,
                        "timestamp": time.time(),
                        "workers": {
                            env_id: {
                                "reward": reward_dict[env_id],
                                "metrics": info_dict[env_id]["metrics"],
                                "enforced_policy": info_dict[env_id]["enforced_policy"],
                            }
                            for env_id in obs_dict
                        },
                    }
                    broker.publish_event("environment.telemetry", telemetry_payload)
                    broker.publish_event(
                        "training.events",
                        {
                            "event_type": "training_progress",
                            "experiment_id": experiment_id,
                            "episode": ep,
                            "step": step,
                            "max_episodes": max_episodes,
                            "steps_per_episode": steps_per_episode,
                        },
                    )

                    time.sleep(0.01)

                if cancelled:
                    # Discard incomplete rollout transitions
                    self.agent.reset_rollout()
                    break

                ppo_stats = self.agent.update(ppo_epochs=2, batch_size=32)
                ep_duration = time.monotonic() - ep_start

                b_latest_info = latest_infos.get("env_b_adaptive", {})
                ep_attack_steps = int(b_latest_info.get("attack_attempts", 0))
                ep_detected_steps = int(b_latest_info.get("detected_attacks", 0))
                ep_blocked_steps = int(b_latest_info.get("blocked_attacks", 0))
                ep_successful_attacks = int(b_latest_info.get("successful_attacks", 0))

                worker_summaries = {env_id: inf.get("metrics", {}) for env_id, inf in latest_infos.items()}
                metric_entry = {
                    "experiment_id": experiment_id,
                    "episode": ep,
                    "status": "completed",
                    "duration_seconds": round(ep_duration, 4),
                    "timestamp": time.time(),
                    "rewards": episode_rewards,
                    "worker_metrics": worker_summaries,
                    "attack_attempts": ep_attack_steps,
                    "detected_attacks": ep_detected_steps,
                    "blocked_attacks": ep_blocked_steps,
                    "successful_attacks": ep_successful_attacks,
                    "ppo_loss": ppo_stats.get("policy_loss", 0.0),
                    "value_loss": ppo_stats.get("value_loss", 0.0),
                    "entropy": ppo_stats.get("mean_entropy", 0.0),
                }
                self.metrics_history.append(metric_entry)
                self.experiments[experiment_id]["episodes"].append(metric_entry)

                scenario_name = self.experiments[experiment_id].get("scenario_name", "black_sky")
                persistence_service.persist_episode_records(
                    experiment_id=experiment_id,
                    environment_id="env_b_adaptive",
                    scenario_name=scenario_name,
                    step_records=ep_step_records,
                    final_metrics=worker_summaries.get("env_b_adaptive", {}),
                )

                if self.checkpoint_path:
                    self.agent.save_checkpoint(self.checkpoint_path)

                broker.publish_event(
                    "rl.training_metrics",
                    {
                        "event_type": "rl.training_metrics",
                        "experiment_id": experiment_id,
                        "episode": ep,
                        "metrics": metric_entry,
                    },
                )
                logger.info(
                    "Episode %d/%d complete. PPO Loss: %.4f", ep, max_episodes, ppo_stats.get("policy_loss", 0.0)
                )

        except InterruptedError as exc:
            cancelled = True
            logger.info("Training %s interrupted: %s", experiment_id, exc)
        except Exception as exc:
            failure_error = str(exc)
            logger.exception("Training loop failed for %s: %s", experiment_id, exc)
        finally:
            with self._lock:
                self.is_running = False
                self.is_paused = False
                self._cleanup_workers_locked()
                ended_iso = datetime.now(timezone.utc).isoformat()
                self.experiments[experiment_id]["ended_at"] = ended_iso

                if failure_error is not None:
                    self.last_error = failure_error
                    self.last_outcome = "failed"
                    self.state = TrainingState.FAILED
                    self.experiments[experiment_id]["status"] = TrainingState.FAILED.value
                    self.experiments[experiment_id]["error"] = failure_error
                elif cancelled or self._stop_event.is_set():
                    self.last_outcome = "stopped"
                    self.state = TrainingState.IDLE
                    self.experiments[experiment_id]["status"] = "CANCELLED"
                else:
                    self.last_outcome = "completed"
                    self.state = TrainingState.COMPLETED
                    self.experiments[experiment_id]["status"] = TrainingState.COMPLETED.value

            if failure_error is not None:
                broker.publish_event(
                    "training.events",
                    {
                        "event_type": "training_failed",
                        "experiment_id": experiment_id,
                        "error": failure_error,
                    },
                )
            elif cancelled or self._stop_event.is_set():
                broker.publish_event(
                    "training.events",
                    {
                        "event_type": "training_stopped",
                        "experiment_id": experiment_id,
                    },
                )
            else:
                broker.publish_event(
                    "training.events",
                    {
                        "event_type": "training_completed",
                        "experiment_id": experiment_id,
                        "total_episodes": max_episodes,
                    },
                )
                broker.publish_event(
                    "experiment.completed",
                    {
                        "event_type": "experiment.completed",
                        "experiment_id": experiment_id,
                        "total_episodes": max_episodes,
                    },
                )

            logger.info("Central training process finished (%s): outcome=%s", experiment_id, self.last_outcome)


# Global Singleton Service
trainer_service = CentralTrainingService()
