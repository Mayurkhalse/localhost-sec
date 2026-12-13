"""
WebSocket Telemetry Broadcaster.
Streams real-time simulation updates and training metrics to connected clients
using independent bounded per-client asyncio.Queues backed by Redis Pub/Sub.
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Set

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.app.telemetry.redis_broker import broker

router = APIRouter(tags=["WebSockets"])
logger = logging.getLogger("localhost.ws")


class ConnectionManager:
    """Tracks active WebSocket connections for diagnostics and clean shutdown."""

    def __init__(self) -> None:
        self.active_connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active_connections.add(websocket)
        logger.info("WebSocket client connected. Active connections: %d", len(self.active_connections))

    def disconnect(self, websocket: WebSocket) -> None:
        self.active_connections.discard(websocket)
        logger.info("WebSocket client disconnected. Active connections: %d", len(self.active_connections))


ws_manager = ConnectionManager()


@router.websocket("/ws/v1/experiments/{experiment_id}")
async def websocket_experiment_telemetry(websocket: WebSocket, experiment_id: str) -> None:
    """
    Real-time WebSocket endpoint streaming:
    - environment.telemetry
    - rl.training_metrics
    - ddps.actions
    - experiment.completed
    - training_* / simulation_* lifecycle events
    """
    await ws_manager.connect(websocket)
    subscription = broker.register_client(experiment_id=experiment_id)
    lazy_init = broker._subscriber_task is None or broker._subscriber_task.done()

    try:
        # Ensure async subscriber is initialized if app was launched without lifespan (e.g. TestClient)
        if lazy_init:
            await broker.initialize_async(loop=asyncio.get_running_loop())

        # Send immediate handshake with broker mode metadata
        await websocket.send_json(
            {
                "event_type": "websocket.connected",
                "experiment_id": experiment_id,
                "client_id": subscription.client_id,
                "degraded_mode": broker.degraded_mode,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

        # Stream exclusively from this client's independent bounded queue
        while True:
            event = await subscription.queue.get()
            await websocket.send_json(event)

    except WebSocketDisconnect:
        pass
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.debug("WebSocket stream terminated for %s: %s", experiment_id, exc)
    finally:
        broker.unregister_client(subscription)
        ws_manager.disconnect(websocket)
        if lazy_init and not ws_manager.active_connections:
            await broker.shutdown_async()
