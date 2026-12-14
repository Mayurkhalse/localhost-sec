"""
Redis Event Broker & Telemetry Pub/Sub (Domain A & B Orchestration).
Provides reliable Redis Pub/Sub distribution with per-client bounded asyncio.Queue
fan-out, automatic reconnection, and explicit degraded-mode fallback when Redis is offline.
"""

import asyncio
import json
import logging
import os
import socket
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Deque, Dict, Optional, Set

from dotenv import load_dotenv

load_dotenv()
logger = logging.getLogger("localhost.redis")

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6380"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))
REDIS_PASSWORD = os.getenv("REDIS_PASSWORD", None)
WS_CLIENT_QUEUE_SIZE = int(os.getenv("WS_CLIENT_QUEUE_SIZE", "100"))


@dataclass(eq=False)
class ClientSubscription:
    """Represents a single WebSocket subscriber with its own bounded queue and tenant scope."""

    client_id: str
    experiment_id: Optional[str]
    queue: asyncio.Queue[Dict[str, Any]]
    tenant_id: str = "default"
    user_id: Optional[str] = None
    dropped_events: int = 0
    seen_event_ids: Deque[str] = field(default_factory=lambda: deque(maxlen=256))
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class RedisTelemetryBroker:
    """
    High-frequency telemetry and event broker backed by Redis Pub/Sub.

    Overflow policy:
        Each WebSocket client owns a bounded `asyncio.Queue(maxsize=WS_CLIENT_QUEUE_SIZE)`.
        If a slow client's queue is full, the oldest queued event is dropped to make room
        for the newest event (`drop_oldest`), preventing one slow client from blocking
        other clients or causing unbounded memory growth.
    """

    SUBSCRIBED_PATTERNS = ("*",)

    def __init__(
        self,
        host: str = REDIS_HOST,
        port: int = REDIS_PORT,
        db: int = REDIS_DB,
        password: Optional[str] = REDIS_PASSWORD,
        queue_size: int = WS_CLIENT_QUEUE_SIZE,
    ):
        self.host = host
        self.port = port
        self.db = db
        self.password = password
        self.queue_size = max(1, queue_size)

        self.is_connected = False
        self.degraded_mode = True
        self.client: Any = None
        self._async_client: Any = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._subscriber_task: Optional[asyncio.Task[None]] = None
        self._stop_requested = False
        self._pubsub_ready = False

        self._subscribers: Set[ClientSubscription] = set()
        self._recent_events: Deque[Dict[str, Any]] = deque(maxlen=100)
        self.malformed_events_count = 0
        self.published_events_count = 0
        self.duplicate_events_count = 0

        self._connect_sync()

    def _connect_sync(self) -> bool:
        """Attempts a fast synchronous connection to Redis for thread-based publishers."""
        try:
            with socket.create_connection((self.host, self.port), timeout=0.15):
                pass

            import redis

            client = redis.Redis(
                host=self.host,
                port=self.port,
                db=self.db,
                password=self.password,
                decode_responses=True,
                socket_timeout=0.5,
                socket_connect_timeout=0.2,
            )
            client.ping()
            self.client = client
            self.is_connected = True
            self.degraded_mode = False
            logger.info("Connected to Redis at %s:%s/%s", self.host, self.port, self.db)
            return True
        except Exception:
            self.client = None
            self.is_connected = False
            self.degraded_mode = True
            return False

    async def initialize_async(
        self,
        loop: Optional[asyncio.AbstractEventLoop] = None,
        async_client: Any = None,
    ) -> None:
        """Initializes async Redis subscriber task during FastAPI startup."""
        self._loop = loop or asyncio.get_running_loop()
        self._stop_requested = False

        if async_client is not None:
            self._async_client = async_client
        elif self._async_client is None:
            try:
                import redis.asyncio as aioredis

                self._async_client = aioredis.Redis(
                    host=self.host,
                    port=self.port,
                    db=self.db,
                    password=self.password,
                    decode_responses=True,
                    socket_timeout=1.0,
                    socket_connect_timeout=0.5,
                )
            except Exception as exc:
                logger.warning("Failed to create async Redis client, running in degraded mode: %s", exc)
                self._async_client = None

        if self._subscriber_task is None or self._subscriber_task.done():
            self._subscriber_task = self._loop.create_task(
                self._redis_subscriber_loop(),
                name="redis-telemetry-subscriber",
            )

    async def shutdown_async(self) -> None:
        """Cleanly cancels subscriber task and closes Redis connections."""
        self._stop_requested = True

        if self._subscriber_task and not self._subscriber_task.done():
            self._subscriber_task.cancel()
            try:
                await self._subscriber_task
            except asyncio.CancelledError:
                pass
        self._subscriber_task = None
        self._pubsub_ready = False

        if self._async_client is not None:
            try:
                await self._async_client.aclose()
            except Exception:
                try:
                    await self._async_client.close()
                except Exception:
                    pass
            self._async_client = None

        if self.client is not None:
            try:
                self.client.close()
            except Exception:
                pass
            self.client = None

        self.is_connected = False
        self.degraded_mode = True

    def register_client(
        self,
        experiment_id: Optional[str] = None,
        tenant_id: str = "default",
        user_id: Optional[str] = None,
    ) -> ClientSubscription:
        """Registers a WebSocket client with an independent bounded asyncio.Queue and tenant scope."""
        sub = ClientSubscription(
            client_id=str(uuid.uuid4()),
            experiment_id=experiment_id,
            queue=asyncio.Queue(maxsize=self.queue_size),
            tenant_id=(tenant_id or "default").strip(),
            user_id=user_id,
        )
        self._subscribers.add(sub)
        return sub

    def unregister_client(self, subscription: ClientSubscription) -> None:
        """Removes a disconnected WebSocket client from the subscriber registry."""
        self._subscribers.discard(subscription)

    @staticmethod
    def build_event_envelope(channel: str, event_data: Dict[str, Any]) -> Dict[str, Any]:
        """Normalizes an event payload into a consistent envelope while preserving existing fields."""
        envelope = dict(event_data)
        for bad_key in ("password", "secret", "token", "api_key", "authorization"):
            envelope.pop(bad_key, None)
        envelope.setdefault("event_id", str(uuid.uuid4()))
        envelope.setdefault("event_type", channel)
        envelope.setdefault("tenant_id", "default")
        envelope.setdefault("correlation_id", "system")
        envelope.setdefault("resource_id", str(envelope.get("experiment_id") or ""))
        envelope.setdefault("schema_version", "1.0")
        if "timestamp" not in envelope:
            envelope["timestamp"] = datetime.now(timezone.utc).isoformat()
        elif isinstance(envelope["timestamp"], (int, float)) and "iso_timestamp" not in envelope:
            envelope["iso_timestamp"] = datetime.now(timezone.utc).isoformat()
        if "payload" not in envelope:
            envelope["payload"] = {}
        return envelope

    def _enqueue_for_client(self, sub: ClientSubscription, event: Dict[str, Any]) -> None:
        """Non-blocking delivery to a single client queue with tenant isolation, dedup, and drop-oldest."""
        event_tenant = str(event.get("tenant_id") or "default").strip()
        if event_tenant != "default" and sub.tenant_id != event_tenant:
            return
        if sub.experiment_id and event.get("experiment_id"):
            if event["experiment_id"] != sub.experiment_id:
                return
        ev_id = str(event.get("event_id") or "")
        if ev_id:
            if ev_id in sub.seen_event_ids:
                self.duplicate_events_count += 1
                return
            sub.seen_event_ids.append(ev_id)
        if sub.queue.full():
            try:
                sub.queue.get_nowait()
                sub.dropped_events += 1
            except asyncio.QueueEmpty:
                pass
        try:
            sub.queue.put_nowait(event)
        except asyncio.QueueFull:
            sub.dropped_events += 1

    def _fanout_local(self, event: Dict[str, Any]) -> None:
        """Delivers an event to all registered client queues on the event loop."""
        for sub in list(self._subscribers):
            self._enqueue_for_client(sub, event)

    def _schedule_local_fanout(self, event: Dict[str, Any]) -> None:
        """Thread-safe scheduling of local fanout onto the FastAPI event loop."""
        if not self._subscribers:
            return
        if self._loop and self._loop.is_running():
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is self._loop:
                self._fanout_local(event)
            else:
                self._loop.call_soon_threadsafe(self._fanout_local, event)
        else:
            # Synchronous fallback when no event loop is running (e.g. unit tests)
            self._fanout_local(event)

    def publish_event(self, channel: str, event_data: Dict[str, Any]) -> bool:
        """
        Publishes a structured JSON event to Redis Pub/Sub.

        Returns True if published to Redis, False if operating in degraded mode or if
        Redis publishing failed (in which case local in-process subscribers still
        receive the event via their bounded queues).
        """
        envelope = self.build_event_envelope(channel, event_data)
        serialized = json.dumps(envelope)
        self._recent_events.append({"channel": channel, "data": envelope})
        self.published_events_count += 1

        if not self.is_connected and self.client is None:
            self._connect_sync()

        if self.is_connected and self.client is not None:
            try:
                self.client.publish(channel, serialized)
                self.degraded_mode = False
                # If the async subscriber task is not active or not yet subscribed,
                # still deliver to any local subscribers directly (seen_event_ids deduplicates).
                if self._subscriber_task is None or self._subscriber_task.done() or not self._pubsub_ready:
                    self._schedule_local_fanout(envelope)
                return True
            except Exception as exc:
                logger.warning("Redis publish failed on channel %s, entering degraded mode: %s", channel, exc)
                self.is_connected = False
                self.degraded_mode = True

        # Degraded mode: deliver locally to in-process WebSocket subscribers without claiming Redis success
        self.degraded_mode = True
        self._schedule_local_fanout(envelope)
        return False

    async def publish_event_async(self, channel: str, event_data: Dict[str, Any]) -> bool:
        """Async variant of publish_event for async routes and tests."""
        envelope = self.build_event_envelope(channel, event_data)
        serialized = json.dumps(envelope)
        self._recent_events.append({"channel": channel, "data": envelope})
        self.published_events_count += 1

        if self._async_client is not None:
            try:
                await self._async_client.publish(channel, serialized)
                self.is_connected = True
                self.degraded_mode = False
                if self._subscriber_task is None or self._subscriber_task.done():
                    self._fanout_local(envelope)
                return True
            except Exception as exc:
                logger.warning("Async Redis publish failed on %s: %s", channel, exc)
                self.is_connected = False
                self.degraded_mode = True

        self.degraded_mode = True
        self._fanout_local(envelope)
        return False

    async def _redis_subscriber_loop(self) -> None:
        """Background task subscribing to Redis Pub/Sub and fanning out to client queues."""
        backoff = 1.0
        while not self._stop_requested:
            if self._async_client is None:
                self.is_connected = False
                self.degraded_mode = True
                await asyncio.sleep(backoff)
                backoff = min(5.0, backoff * 2)
                continue

            pubsub = None
            try:
                await self._async_client.ping()
                self.is_connected = True
                self.degraded_mode = False
                backoff = 1.0

                pubsub = self._async_client.pubsub()
                await pubsub.psubscribe(*self.SUBSCRIBED_PATTERNS)
                self._pubsub_ready = True
                logger.info("Async Redis Pub/Sub subscriber active.")

                while not self._stop_requested:
                    message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.5)
                    if message is None:
                        await asyncio.sleep(0.01)
                        continue
                    raw_data = message.get("data")
                    if raw_data is None:
                        continue
                    try:
                        if isinstance(raw_data, bytes):
                            raw_data = raw_data.decode("utf-8")
                        parsed = json.loads(raw_data) if isinstance(raw_data, str) else raw_data
                        if not isinstance(parsed, dict):
                            raise ValueError("Event payload must be a JSON object")
                        self._fanout_local(parsed)
                    except Exception as parse_exc:
                        self.malformed_events_count += 1
                        logger.warning("Ignored malformed Redis Pub/Sub event: %s", parse_exc)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self.is_connected = False
                self.degraded_mode = True
                logger.debug("Redis subscriber disconnected (%s); retrying in %.1fs", exc, backoff)
                await asyncio.sleep(backoff)
                backoff = min(5.0, backoff * 2)
            finally:
                self._pubsub_ready = False
                if pubsub is not None:
                    try:
                        await pubsub.punsubscribe(*self.SUBSCRIBED_PATTERNS)
                    except Exception:
                        pass
                    try:
                        await pubsub.aclose()
                    except Exception:
                        try:
                            await pubsub.close()
                        except Exception:
                            pass

    def get_status(self) -> Dict[str, Any]:
        """Returns broker health and subscriber metrics."""
        return {
            "redis_connected": self.is_connected,
            "degraded_mode": self.degraded_mode,
            "active_subscribers": len(self._subscribers),
            "queue_size": self.queue_size,
            "published_events": self.published_events_count,
            "malformed_events": self.malformed_events_count,
            "duplicate_events": self.duplicate_events_count,
            "subscriber_task_running": bool(self._subscriber_task and not self._subscriber_task.done()),
        }

    def get_recent_events(self, limit: int = 50) -> list[Dict[str, Any]]:
        """Returns the most recent buffered events for diagnostics."""
        if limit <= 0:
            return []
        return list(self._recent_events)[-limit:]


# Global singleton instance
broker = RedisTelemetryBroker()
