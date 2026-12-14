"""
Evidence-Backed Attack Graph Intelligence (Sprint 07 / 07.1).
Constructs bounded, scope-isolated attack graphs from persisted AEGIS/intel evidence
and persists/queries Neo4j 5 via idempotent Cypher MERGE when available,
returning an explicit degraded state offline.
"""

import os
import socket
import time
import uuid
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.intelligence.service import intel_service
from backend.db.models import AttackGraphMetadata, SecurityIncident
from backend.db.neo4j_ephemeral import NEO4J_PASSWORD, NEO4J_URI, NEO4J_USER, EphemeralGraphManager

MAX_GRAPH_DEPTH = 5
MAX_GRAPH_NODES = 100
VALID_RELATIONSHIPS = {"ORIGINATED_FROM", "TARGETS", "MAPS_TO", "ENRICHED_BY"}


class AttackGraphNode(BaseModel):
    node_id: str
    node_type: str  # source | asset | incident | technique | indicator
    label: str
    scope_id: str = "default"
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AttackGraphEdge(BaseModel):
    edge_id: str
    source_id: str
    target_id: str
    relationship: str  # ORIGINATED_FROM | TARGETS | MAPS_TO | ENRICHED_BY
    evidence_ref: str
    confidence: float = Field(0.0, ge=0.0, le=1.0)


class AttackPath(BaseModel):
    path_id: str
    nodes: List[str]
    edges: List[str]
    techniques: List[str]
    confidence: float
    explanation: str


class AttackGraphQuery(BaseModel):
    scope_id: str = "default"
    incident_id: Optional[str] = None
    source_id: Optional[str] = None
    max_depth: int = Field(3, ge=1, le=MAX_GRAPH_DEPTH)


class AttackGraphExplanation(BaseModel):
    graph_id: str
    scope_id: str
    nodes: List[AttackGraphNode] = Field(default_factory=list)
    edges: List[AttackGraphEdge] = Field(default_factory=list)
    attack_paths: List[AttackPath] = Field(default_factory=list)
    neo4j_backed: bool = False
    degraded: bool = False
    detail: str = ""
    build_latency_ms: float = 0.0


class AttackGraphService:
    """Constructs evidence-backed attack graphs with live Neo4j persistence and explicit degraded fallback."""

    def __init__(self, graph_manager: Optional[EphemeralGraphManager] = None) -> None:
        self.graph_manager = graph_manager or EphemeralGraphManager()

    def _get_sync_neo4j_driver(self):
        # Respect injected offline mock graph_manager (used in unit tests)
        if not isinstance(self.graph_manager, EphemeralGraphManager):
            return self.graph_manager._get_driver()

        uri = os.getenv("NEO4J_URI", self.graph_manager.uri or NEO4J_URI)
        user = os.getenv("NEO4J_USER", self.graph_manager.user or NEO4J_USER)
        password = os.getenv("NEO4J_PASSWORD", self.graph_manager.password or NEO4J_PASSWORD)
        try:
            parsed = urlparse(uri)
            host = parsed.hostname or "localhost"
            port = parsed.port or 7687
            with socket.create_connection((host, port), timeout=0.15):
                pass
            from neo4j import GraphDatabase

            drv = GraphDatabase.driver(uri, auth=(user, password), connection_timeout=1.0)
            drv.verify_connectivity()
            return drv
        except Exception:
            return None

    def _persist_to_neo4j(
        self, driver: Any, scope: str, nodes: List[AttackGraphNode], edges: List[AttackGraphEdge]
    ) -> int:
        persisted_paths = 0
        with driver.session() as session:
            for n in nodes:
                session.run(
                    """
                    MERGE (a:AttackNode {node_id: $node_id, scope_id: $scope_id})
                    SET a.node_type = $node_type, a.label = $label
                    """,
                    node_id=n.node_id,
                    scope_id=scope,
                    node_type=n.node_type,
                    label=n.label,
                )
            for e in edges:
                rel = e.relationship if e.relationship in VALID_RELATIONSHIPS else "TARGETS"
                session.run(
                    f"""
                    MATCH (s:AttackNode {{node_id: $src, scope_id: $scope_id}})
                    MATCH (t:AttackNode {{node_id: $tgt, scope_id: $scope_id}})
                    MERGE (s)-[r:{rel} {{edge_id: $edge_id, scope_id: $scope_id}}]->(t)
                    SET r.evidence_ref = $evidence_ref, r.confidence = $confidence
                    """,
                    src=e.source_id,
                    tgt=e.target_id,
                    scope_id=scope,
                    edge_id=e.edge_id,
                    evidence_ref=e.evidence_ref,
                    confidence=float(e.confidence),
                )
            rec = session.run(
                """
                MATCH (s:AttackNode {scope_id: $scope_id})-[r]->(t:AttackNode {scope_id: $scope_id})
                RETURN count(r) AS rel_count
                """,
                scope_id=scope,
            ).single()
            persisted_paths = int(rec["rel_count"]) if rec else 0
        return persisted_paths

    def cleanup_scope(self, scope_id: str) -> int:
        """Deletes only explicitly scoped test-owned AttackNodes in Neo4j."""
        clean_scope = (scope_id or "").strip()
        if not clean_scope or clean_scope in {"default", "*"}:
            raise ValueError("Explicit non-default scope_id is required for cleanup_scope")
        drv = self._get_sync_neo4j_driver()
        if not drv:
            return 0
        try:
            with drv.session() as session:
                rec = session.run(
                    """
                    MATCH (n:AttackNode {scope_id: $scope_id})
                    DETACH DELETE n
                    RETURN count(n) AS deleted
                    """,
                    scope_id=clean_scope,
                ).single()
                return int(rec["deleted"]) if rec else 0
        finally:
            if hasattr(drv, "close"):
                drv.close()

    def build_graph(self, db: Session, query: AttackGraphQuery) -> AttackGraphExplanation:
        t0 = time.monotonic()
        scope = (query.scope_id or "default").strip()
        inc_q = db.query(SecurityIncident)
        if query.incident_id:
            inc_q = inc_q.filter(SecurityIncident.incident_id == uuid.UUID(query.incident_id))
        if query.source_id:
            inc_q = inc_q.filter(SecurityIncident.source_id == query.source_id.strip())
        if scope and scope != "default":
            inc_q = inc_q.filter(SecurityIncident.correlation_key.like(f"{scope}:%"))

        incidents = inc_q.order_by(SecurityIncident.created_at.asc()).limit(25).all()
        nodes: Dict[str, AttackGraphNode] = {}
        edges: List[AttackGraphEdge] = []
        paths: List[AttackPath] = []

        for inc in incidents:
            if len(nodes) >= MAX_GRAPH_NODES:
                break
            src_nid = f"src:{inc.source_id}"
            tgt_nid = f"asset:{inc.target_service}"
            inc_nid = f"inc:{inc.incident_id}"
            tech_nid = f"mitre:{inc.technique_id}"

            nodes.setdefault(
                src_nid, AttackGraphNode(node_id=src_nid, node_type="source", label=inc.source_id, scope_id=scope)
            )
            nodes.setdefault(
                tgt_nid, AttackGraphNode(node_id=tgt_nid, node_type="asset", label=inc.target_service, scope_id=scope)
            )
            nodes.setdefault(
                inc_nid,
                AttackGraphNode(
                    node_id=inc_nid,
                    node_type="incident",
                    label=f"{inc.technique_id} ({inc.severity})",
                    scope_id=scope,
                    metadata={"status": inc.status, "detection_count": inc.detection_count},
                ),
            )
            nodes.setdefault(
                tech_nid,
                AttackGraphNode(node_id=tech_nid, node_type="technique", label=inc.technique_id, scope_id=scope),
            )

            e1 = AttackGraphEdge(
                edge_id=f"e:{src_nid}->{inc_nid}",
                source_id=src_nid,
                target_id=inc_nid,
                relationship="ORIGINATED_FROM",
                evidence_ref=f"incident:{inc.incident_id}",
                confidence=0.9,
            )
            e2 = AttackGraphEdge(
                edge_id=f"e:{inc_nid}->{tgt_nid}",
                source_id=inc_nid,
                target_id=tgt_nid,
                relationship="TARGETS",
                evidence_ref=f"incident:{inc.incident_id}",
                confidence=0.95,
            )
            e3 = AttackGraphEdge(
                edge_id=f"e:{inc_nid}->{tech_nid}",
                source_id=inc_nid,
                target_id=tech_nid,
                relationship="MAPS_TO",
                evidence_ref=f"incident:{inc.incident_id}",
                confidence=0.92,
            )
            edges.extend([e1, e2, e3])

            try:
                intel = intel_service.lookup(inc.source_id, indicator_type="ip")
                if intel.reputation in ("malicious", "suspicious"):
                    ind_nid = f"ioc:{intel.indicator}"
                    nodes.setdefault(
                        ind_nid,
                        AttackGraphNode(
                            node_id=ind_nid,
                            node_type="indicator",
                            label=f"{intel.indicator} ({intel.reputation})",
                            scope_id=scope,
                        ),
                    )
                    edges.append(
                        AttackGraphEdge(
                            edge_id=f"e:{src_nid}->{ind_nid}",
                            source_id=src_nid,
                            target_id=ind_nid,
                            relationship="ENRICHED_BY",
                            evidence_ref=f"intel:{intel.indicator}",
                            confidence=intel.confidence,
                        )
                    )
            except ValueError:
                pass

            paths.append(
                AttackPath(
                    path_id=f"path:{inc.incident_id}",
                    nodes=[src_nid, inc_nid, tgt_nid, tech_nid][: query.max_depth + 1],
                    edges=[e1.edge_id, e2.edge_id, e3.edge_id][: query.max_depth],
                    techniques=[inc.technique_id],
                    confidence=0.9,
                    explanation=f"Evidence-backed path from {inc.source_id} to {inc.target_service} via {inc.technique_id}",
                )
            )

        neo4j_ok = False
        degraded = True
        rel_count = 0
        driver = self._get_sync_neo4j_driver()
        if driver is not None:
            try:
                rel_count = self._persist_to_neo4j(driver, scope, list(nodes.values()), edges)
                neo4j_ok = True
                degraded = False
            except Exception:
                neo4j_ok = False
                degraded = True
            finally:
                if hasattr(driver, "close"):
                    driver.close()

        detail = (
            f"Attack graph persisted in Neo4j 5 ({rel_count} scoped relationships)"
            if neo4j_ok
            else "DEGRADED: Neo4j unavailable; constructed evidence-backed graph from PostgreSQL records without fabrication"
        )
        latency_ms = round((time.monotonic() - t0) * 1000.0, 2)
        gid = uuid.uuid4()
        db.add(
            AttackGraphMetadata(
                graph_id=gid,
                scope_id=scope,
                incident_id=uuid.UUID(query.incident_id) if query.incident_id else None,
                node_count=len(nodes),
                edge_count=len(edges),
                neo4j_backed=neo4j_ok,
                degraded=degraded,
                build_latency_ms=latency_ms,
            )
        )
        db.commit()

        return AttackGraphExplanation(
            graph_id=str(gid),
            scope_id=scope,
            nodes=list(nodes.values()),
            edges=edges,
            attack_paths=paths,
            neo4j_backed=neo4j_ok,
            degraded=degraded,
            detail=detail,
            build_latency_ms=latency_ms,
        )


attack_graph_service = AttackGraphService()
