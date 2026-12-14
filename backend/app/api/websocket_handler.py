"""
WebSocket Telemetry Broadcaster.
Streams real-time simulation updates and training metrics to connected clients
using independent bounded per-client asyncio.Queues backed by Redis Pub/Sub.
"""

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Set

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.app.auth.security import decode_access_token, permissions_for_roles
from backend.app.distributed.outbox import outbox_service
from backend.app.telemetry.redis_broker import broker
from backend.db.models import Organization, OrganizationMembership, User
from backend.db.postgres import get_db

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


def _extract_ws_token(websocket: WebSocket) -> Optional[str]:
    q_tok = websocket.query_params.get("token")
    if q_tok:
        return q_tok.strip()
    auth_hdr = websocket.headers.get("authorization", "")
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    return None


def _authorize_ws(websocket: WebSocket, required_permission: str = "telemetry:view") -> Optional[Dict[str, Any]]:
    token = _extract_ws_token(websocket)
    if not token:
        return None
    try:
        claims = decode_access_token(token)
        raw_roles = claims.get("roles")
        roles = [str(r) for r in raw_roles] if isinstance(raw_roles, list) else []
        sub_str = str(claims.get("sub") or "")
        uid = uuid.UUID(sub_str)
        tenant_id = "default"

        db_gen = get_db()
        db = next(db_gen)
        try:
            u = db.query(User).filter_by(user_id=uid).first()
            if u is not None and not u.is_active:
                return None
            req_org = (websocket.query_params.get("org_id") or websocket.headers.get("x-organization-id") or "").strip()
            if req_org and req_org != "default":
                org = db.query(Organization).filter_by(slug=req_org).first()
                if not org or org.status != "ACTIVE":
                    return None
                mem = (
                    db.query(OrganizationMembership).filter_by(org_id=org.org_id, user_id=uid, status="ACTIVE").first()
                )
                if not mem:
                    return None
                roles = [mem.role_name.upper()]
                tenant_id = org.slug
            else:
                mem = db.query(OrganizationMembership).filter_by(user_id=uid, status="ACTIVE").first()
                if mem:
                    org = db.query(Organization).filter_by(org_id=mem.org_id).first()
                    if not org or org.status != "ACTIVE":
                        return None
                    roles = [mem.role_name.upper()]
                    tenant_id = org.slug
                elif db.query(OrganizationMembership).filter_by(user_id=uid).first() is not None:
                    # Membership revoked/suspended
                    return None
        finally:
            db_gen.close()

        perms = permissions_for_roles(roles)
        if required_permission not in perms:
            return None
        return {"user_id": sub_str or "authenticated", "tenant_id": tenant_id, "permissions": perms}
    except Exception:
        return None


async def _stream_subscription(
    websocket: WebSocket,
    experiment_id: Optional[str],
    stream_label: str,
    tenant_id: str = "default",
    user_id: Optional[str] = None,
) -> None:
    await ws_manager.connect(websocket)
    subscription = broker.register_client(experiment_id=experiment_id, tenant_id=tenant_id, user_id=user_id)
    lazy_init = broker._subscriber_task is None or broker._subscriber_task.done()

    try:
        if lazy_init:
            await broker.initialize_async(loop=asyncio.get_running_loop())

        await websocket.send_json(
            {
                "event_id": str(uuid.uuid4()),
                "event_type": "websocket.connected",
                "tenant_id": tenant_id,
                "experiment_id": experiment_id or "platform",
                "client_id": subscription.client_id,
                "degraded_mode": broker.degraded_mode,
                "schema_version": "1.0",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

        # Replay missed outbox events when ?since=ISO_TIMESTAMP is supplied on reconnect
        since_ts = websocket.query_params.get("since")
        if since_ts and tenant_id:
            db_gen = get_db()
            db = next(db_gen)
            try:
                missed = outbox_service.list_events_since(db, tenant_id=tenant_id, since_iso=since_ts, limit=50)
                for ev in missed:
                    ev_id = str(ev.get("event_id") or "")
                    if ev_id and ev_id not in subscription.seen_event_ids:
                        subscription.seen_event_ids.append(ev_id)
                        await websocket.send_json(ev)
            finally:
                db_gen.close()

        while True:
            try:
                event = await asyncio.wait_for(subscription.queue.get(), timeout=20.0)
                await websocket.send_json(event)
            except asyncio.TimeoutError:
                await websocket.send_json(
                    {
                        "event_type": "websocket.heartbeat",
                        "tenant_id": tenant_id,
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    }
                )

    except WebSocketDisconnect:
        pass
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logger.debug("WebSocket stream terminated for %s: %s", stream_label, exc)
    finally:
        broker.unregister_client(subscription)
        ws_manager.disconnect(websocket)
        if lazy_init and not ws_manager.active_connections:
            await broker.shutdown_async()


@router.websocket("/ws/v1/experiments/{experiment_id}")
async def websocket_experiment_telemetry(websocket: WebSocket, experiment_id: str) -> None:
    """
    Real-time WebSocket endpoint streaming simulation & training telemetry.
    Validates JWT + telemetry:view when credentials are supplied.
    """
    auth_ctx: Optional[Dict[str, Any]] = None
    if _extract_ws_token(websocket) is not None:
        auth_ctx = _authorize_ws(websocket, "telemetry:view")
        if auth_ctx is None:
            await websocket.close(code=1008)
            return
    await _stream_subscription(
        websocket,
        experiment_id=experiment_id,
        stream_label=experiment_id,
        tenant_id=(auth_ctx or {}).get("tenant_id", "default"),
        user_id=(auth_ctx or {}).get("user_id"),
    )


@router.websocket("/ws/v1/platform/events")
async def websocket_platform_events(websocket: WebSocket) -> None:
    """
    RBAC-enforced, tenant-scoped unified platform event stream (requires valid JWT + telemetry:view).
    """
    auth_ctx = _authorize_ws(websocket, "telemetry:view")
    if auth_ctx is None:
        await websocket.close(code=1008)
        return
    await _stream_subscription(
        websocket,
        experiment_id=None,
        stream_label="platform",
        tenant_id=auth_ctx["tenant_id"],
        user_id=auth_ctx["user_id"],
    )
