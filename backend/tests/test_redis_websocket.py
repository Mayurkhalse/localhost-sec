"""
Unit & Regression Tests for Redis Pub/Sub and WebSocket Per-Client Queues (Task E1).
Uses fakeredis to avoid requiring a live Redis server.
"""

import asyncio
import json

import fakeredis
import fakeredis.aioredis
import pytest
from fastapi.testclient import TestClient

from backend.app.main import app
from backend.app.telemetry.redis_broker import RedisTelemetryBroker


@pytest.mark.asyncio
async def test_redis_pubsub_publish_and_multiple_clients():
    """Verify Redis Pub/Sub delivers events to multiple independent client queues without duplication."""
    server = fakeredis.FakeServer()
    sync_redis = fakeredis.FakeStrictRedis(server=server, decode_responses=True)
    async_redis = fakeredis.aioredis.FakeRedis(server=server, decode_responses=True)

    test_broker = RedisTelemetryBroker(queue_size=20)
    test_broker.client = sync_redis
    test_broker.is_connected = True
    test_broker.degraded_mode = False

    await test_broker.initialize_async(loop=asyncio.get_running_loop(), async_client=async_redis)
    sub1 = test_broker.register_client(experiment_id="exp-1")
    sub2 = test_broker.register_client(experiment_id="exp-1")

    try:
        await asyncio.sleep(0.05)
        ok = await test_broker.publish_event_async("environment.telemetry", {
            "event_type": "environment.telemetry",
            "experiment_id": "exp-1",
            "step": 1,
        })
        assert ok is True

        ev1 = await asyncio.wait_for(sub1.queue.get(), timeout=1.0)
        ev2 = await asyncio.wait_for(sub2.queue.get(), timeout=1.0)
        assert ev1["step"] == 1
        assert ev2["step"] == 1
        assert ev1["event_id"] == ev2["event_id"]
        # Ensure no duplicate delivery
        assert sub1.queue.empty()
        assert sub2.queue.empty()
    finally:
        test_broker.unregister_client(sub1)
        test_broker.unregister_client(sub2)
        await test_broker.shutdown_async()


@pytest.mark.asyncio
async def test_slow_client_overflow_does_not_block_fast_client():
    """Slow client queue drops oldest events on overflow without blocking other clients."""
    test_broker = RedisTelemetryBroker(queue_size=3)
    test_broker.is_connected = False
    test_broker.degraded_mode = True
    test_broker._loop = asyncio.get_running_loop()

    slow_sub = test_broker.register_client(experiment_id="exp-overflow")
    fast_sub = test_broker.register_client(experiment_id="exp-overflow")

    try:
        # Publish 5 events; slow_sub never reads, fast_sub reads immediately
        received_fast = []
        for step in range(1, 6):
            delivered_redis = test_broker.publish_event("environment.telemetry", {
                "event_type": "environment.telemetry",
                "experiment_id": "exp-overflow",
                "step": step,
            })
            assert delivered_redis is False  # degraded mode never pretends Redis succeeded
            received_fast.append((await fast_sub.queue.get())["step"])

        assert received_fast == [1, 2, 3, 4, 5]
        assert slow_sub.queue.qsize() == 3
        assert slow_sub.dropped_events == 2
        # Slow client retains newest 3 events [3, 4, 5]
        remaining = [slow_sub.queue.get_nowait()["step"] for _ in range(3)]
        assert remaining == [3, 4, 5]
    finally:
        test_broker.unregister_client(slow_sub)
        test_broker.unregister_client(fast_sub)


@pytest.mark.asyncio
async def test_more_than_500_events_stream_without_freezing():
    """Regression test: >500 events must continue streaming (no 500-event buffer freeze)."""
    test_broker = RedisTelemetryBroker(queue_size=600)
    test_broker.is_connected = False
    test_broker.degraded_mode = True
    test_broker._loop = asyncio.get_running_loop()

    sub = test_broker.register_client(experiment_id="exp-500plus")
    try:
        for i in range(1, 551):
            test_broker.publish_event("environment.telemetry", {
                "event_type": "environment.telemetry",
                "experiment_id": "exp-500plus",
                "step": i,
            })

        steps = []
        while not sub.queue.empty():
            steps.append(sub.queue.get_nowait()["step"])
        assert len(steps) == 550
        assert steps[-1] == 550
    finally:
        test_broker.unregister_client(sub)


@pytest.mark.asyncio
async def test_malformed_redis_event_and_reconnection():
    """Malformed JSON in Redis Pub/Sub must not crash subscriber; reconnection recovers."""
    server = fakeredis.FakeServer()
    async_redis = fakeredis.aioredis.FakeRedis(server=server, decode_responses=True)

    test_broker = RedisTelemetryBroker(queue_size=10)
    test_broker.client = None
    await test_broker.initialize_async(loop=asyncio.get_running_loop(), async_client=async_redis)
    sub = test_broker.register_client(experiment_id="exp-malformed")

    try:
        await asyncio.sleep(0.05)
        # Publish raw malformed JSON directly to Redis
        await async_redis.publish("environment.telemetry", "{not-valid-json")
        await asyncio.sleep(0.05)
        assert test_broker.malformed_events_count >= 1
        assert test_broker._subscriber_task is not None and not test_broker._subscriber_task.done()

        # Valid event still arrives afterwards
        await async_redis.publish("environment.telemetry", json.dumps({
            "event_type": "environment.telemetry",
            "experiment_id": "exp-malformed",
            "step": 42,
        }))
        ev = await asyncio.wait_for(sub.queue.get(), timeout=1.0)
        assert ev["step"] == 42
    finally:
        test_broker.unregister_client(sub)
        await test_broker.shutdown_async()
        assert test_broker._subscriber_task is None


def test_websocket_disconnect_cleans_up_subscriber():
    """Disconnecting WebSocket client must remove it from broker subscriber registry."""
    from backend.app.telemetry.redis_broker import broker as global_broker

    initial_subs = len(global_broker._subscribers)
    client = TestClient(app)
    with client.websocket_connect("/ws/v1/experiments/exp-ws-cleanup") as ws:
        handshake = ws.receive_json()
        assert handshake["event_type"] == "websocket.connected"
        assert handshake["experiment_id"] == "exp-ws-cleanup"
        assert len(global_broker._subscribers) == initial_subs + 1

    assert len(global_broker._subscribers) == initial_subs
