import React, { useEffect, useState } from 'react';
import { Crosshair, GitBranch, Activity, ShieldCheck, AlertTriangle, Lock } from 'lucide-react';
import {
  buildAttackGraph,
  createHunt,
  executeHunt,
  fetchAdaptiveRecommendations,
  fetchBehavioralAnomalies,
  fetchCurrentUser,
  fetchEnterpriseAudit,
  fetchHunts,
  fetchInvestigations,
  fetchOrganizations,
  fetchRetentionPolicies,
  recommendAdaptiveDefense,
  runInvestigation,
} from '../services/api';
import { AutonomousIntelligencePanel } from './AutonomousIntelligencePanel';

interface HuntItem {
  hunt_id: string;
  hunt_type: string;
  status: string;
  match_count: number;
  confidence: number;
  mitre_techniques: string[];
  duration_ms: number;
  evidence?: Array<{ evidence_ref: string; source_type: string; entity: string; summary: string }>;
}

interface GraphData {
  graph_id: string;
  nodes: Array<{ node_id: string; node_type: string; label: string }>;
  edges: Array<{ edge_id: string; source_id: string; target_id: string; relationship: string; evidence_ref: string }>;
  attack_paths: Array<{ path_id: string; techniques: string[]; explanation: string }>;
  neo4j_backed: boolean;
  degraded: boolean;
  detail: string;
}

interface AnomalyItem {
  anomaly_id: string;
  entity: string;
  metric_name: string;
  baseline_value: number;
  observed_value: number;
  deviation_score: number;
  severity: string;
  reason: string;
}

interface InvestigationItem {
  investigation_id: string;
  title: string;
  target_entity: string;
  authoritative_severity: string;
  risk_score: number;
  status: string;
  confirmed_evidence?: Array<{ ref?: string; summary?: string }>;
  ai_hypotheses?: Array<{ reasoning_id?: string; origin?: string; summary?: string }>;
}

interface AdaptiveRecItem {
  recommendation_id: string;
  confidence: number;
  false_positive_risk: string;
  reversibility: string;
  ddps_allowed: boolean;
  requires_human_approval: boolean;
  approval_id?: string | null;
  rationale: string;
}

export const InvestigationWorkbench: React.FC = () => {
  const [user, setUser] = useState<{ username: string; permissions: string[] } | null>(null);
  const [hunts, setHunts] = useState<HuntItem[]>([]);
  const [selectedHunt, setSelectedHunt] = useState<HuntItem | null>(null);
  const [huntType, setHuntType] = useState('ioc');
  const [huntValue, setHuntValue] = useState('198.51.100.42');
  const [graph, setGraph] = useState<GraphData | null>(null);
  const [anomalies, setAnomalies] = useState<AnomalyItem[]>([]);
  const [investigations, setInvestigations] = useState<InvestigationItem[]>([]);
  const [activeReport, setActiveReport] = useState<InvestigationItem | null>(null);
  const [recommendations, setRecommendations] = useState<AdaptiveRecItem[]>([]);
  const [orgs, setOrgs] = useState<Array<{ org_id: string; slug: string; name: string; status: string }>>([]);
  const [enterpriseAudit, setEnterpriseAudit] = useState<Array<{ event_id: string; tenant_id: string; actor_username: string; action: string; resource_type: string; recorded_at: string }>>([]);
  const [retentionPolicies, setRetentionPolicies] = useState<Array<{ policy_id: string; resource_type: string; retention_days: number; legal_hold: boolean }>>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canOperate = Boolean(user?.permissions?.includes('defense:propose'));
  const canViewAudit = Boolean(user?.permissions?.includes('audit:view'));

  async function refreshAll() {
    try {
      const [hList, aList, invList, recList, orgList, auditList, retList] = await Promise.all([
        fetchHunts().catch(() => []),
        fetchBehavioralAnomalies().catch(() => []),
        fetchInvestigations().catch(() => []),
        fetchAdaptiveRecommendations().catch(() => []),
        fetchOrganizations().catch(() => []),
        fetchEnterpriseAudit(10).catch(() => []),
        fetchRetentionPolicies().catch(() => []),
      ]);
      setHunts(hList);
      setAnomalies(aList);
      setInvestigations(invList);
      setRecommendations(recList);
      setOrgs(orgList);
      setEnterpriseAudit(auditList);
      setRetentionPolicies(retList);
    } catch {
      // ignore initial unauthenticated load
    }
  }

  useEffect(() => {
    fetchCurrentUser().then((u) => {
      setUser(u);
      if (u) refreshAll();
    });
  }, []);

  async function handleRunHunt() {
    if (!huntValue.trim()) {
      setError('Enter a target IOC, MITRE technique, or asset name.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const spec =
        huntType === 'mitre'
          ? { technique_id: huntValue.trim() }
          : huntType === 'asset'
            ? { entity: huntValue.trim() }
            : { indicator: huntValue.trim() };
      const created = await createHunt(huntType, spec);
      const executed = await executeHunt(created.hunt_id);
      setSelectedHunt(executed);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Hunt execution failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleBuildGraph() {
    setLoading(true);
    setError(null);
    try {
      const g = await buildAttackGraph({ scope_id: 'default', max_depth: 4 });
      setGraph(g);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Attack graph build failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleRunInvestigation() {
    setLoading(true);
    setError(null);
    try {
      const rep = await runInvestigation({
        title: `Investigation: ${huntValue.trim() || 'app_api'}`,
        target_entity: huntValue.trim() || 'app_api',
        include_ai: false,
      });
      setActiveReport(rep);
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Investigation failed');
    } finally {
      setLoading(false);
    }
  }

  async function handleRecommendDefense() {
    setLoading(true);
    setError(null);
    try {
      await recommendAdaptiveDefense({
        investigation_id: activeReport?.investigation_id,
        submit_for_approval: true,
      });
      await refreshAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Adaptive defense recommendation failed');
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold text-slate-900">Threat Hunting &amp; Investigation Workbench</h1>
          <p className="text-xs text-slate-500">
            Proactive IOC/MITRE hunting, evidence-backed attack graphs, behavioral anomalies, and DDPS-gated adaptive defense.
          </p>
        </div>
        {user && (
          <span className="px-2.5 py-1 rounded bg-slate-100 text-slate-700 text-xs font-mono">
            {user.username} ({canOperate ? 'ANALYST+' : 'READ-ONLY'})
          </span>
        )}
      </div>

      {!user ? (
        <div className="bg-white border border-slate-200 rounded-lg p-6 text-center text-xs text-slate-500 flex items-center justify-center gap-2">
          <Lock className="w-4 h-4 text-slate-400" />
          Sign in on the Cyber-range or Policy stack tab to run hunts, build attack graphs, and inspect investigations.
        </div>
      ) : (
        <>
          {error && (
            <div className="p-3 rounded border border-red-200 bg-red-50 text-xs text-red-700 flex items-center gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              {error}
            </div>
          )}

          {/* 1. Proactive Threat Hunt Builder */}
          <div className="bg-white border border-slate-200 rounded-lg p-5 space-y-3">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-sm font-bold text-slate-800">
                <Crosshair className="w-4 h-4 text-[#dc2626]" />
                Proactive Threat Hunting ({hunts.length})
              </div>
              <div className="flex items-center gap-2">
                <button
                  onClick={handleBuildGraph}
                  disabled={loading}
                  className="px-3 py-1 rounded border border-slate-300 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                >
                  Build Attack Graph
                </button>
                {canOperate && (
                  <button
                    onClick={handleRunInvestigation}
                    disabled={loading}
                    className="px-3 py-1 rounded bg-slate-900 text-white text-xs font-semibold"
                  >
                    Run Investigation
                  </button>
                )}
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <select
                value={huntType}
                onChange={(e) => setHuntType(e.target.value)}
                className="border border-slate-200 rounded px-2.5 py-1.5 text-xs bg-white"
              >
                <option value="ioc">IOC Hunt</option>
                <option value="mitre">MITRE Technique</option>
                <option value="asset">Asset-Centric</option>
                <option value="behavioral">Behavioral</option>
                <option value="historical">Historical Sweep</option>
              </select>
              <input
                type="text"
                value={huntValue}
                onChange={(e) => setHuntValue(e.target.value)}
                placeholder="198.51.100.42, T1078, or app_api"
                className="flex-1 min-w-[200px] border border-slate-200 rounded px-3 py-1.5 text-xs font-mono"
              />
              {canOperate && (
                <button
                  onClick={handleRunHunt}
                  disabled={loading}
                  className="px-3.5 py-1.5 rounded bg-[#dc2626] text-white text-xs font-semibold disabled:opacity-50"
                >
                  {loading ? 'Executing...' : 'Create & Execute Hunt'}
                </button>
              )}
            </div>

            {selectedHunt && (
              <div className="p-3 rounded bg-slate-50 border border-slate-200 text-xs space-y-1.5">
                <div className="font-bold text-slate-800">
                  Hunt {selectedHunt.hunt_id.slice(0, 8)} · {selectedHunt.hunt_type.toUpperCase()} · {selectedHunt.match_count} matches ({selectedHunt.duration_ms} ms)
                </div>
                {(selectedHunt.evidence || []).length === 0 ? (
                  <div className="text-slate-500">No matching evidence found in lookback window.</div>
                ) : (
                  (selectedHunt.evidence || []).slice(0, 5).map((ev) => (
                    <div key={ev.evidence_ref} className="font-mono text-[11px] text-slate-700">
                      [{ev.source_type}] {ev.entity} — {ev.summary}
                    </div>
                  ))
                )}
              </div>
            )}
          </div>

          {/* 2. Attack Graph & Behavioral Anomalies */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-white border border-slate-200 rounded-lg p-5 space-y-2">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-sm font-bold text-slate-800">
                  <GitBranch className="w-4 h-4 text-slate-700" />
                  Attack Graph Intelligence
                </div>
                {graph && (
                  <span
                    className={`px-2 py-0.5 rounded text-[10px] font-bold ${
                      graph.degraded ? 'bg-amber-100 text-amber-800' : 'bg-emerald-100 text-emerald-800'
                    }`}
                  >
                    {graph.neo4j_backed ? 'NEO4J LIVE' : 'DEGRADED (PG FALLBACK)'}
                  </span>
                )}
              </div>
              {!graph ? (
                <div className="text-xs text-slate-400">Click &quot;Build Attack Graph&quot; to inspect evidence-backed paths.</div>
              ) : (
                <div className="space-y-1.5 text-xs">
                  <div className="text-slate-600">
                    {graph.nodes.length} nodes · {graph.edges.length} edges · {graph.attack_paths.length} paths
                  </div>
                  <div className="text-[11px] text-slate-500">{graph.detail}</div>
                  {graph.attack_paths.slice(0, 4).map((p) => (
                    <div key={p.path_id} className="p-2 rounded bg-slate-50 border border-slate-100 text-[11px]">
                      {p.explanation}
                    </div>
                  ))}
                </div>
              )}
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-5 space-y-2">
              <div className="flex items-center gap-2 text-sm font-bold text-slate-800">
                <Activity className="w-4 h-4 text-amber-600" />
                Behavioral Anomalies ({anomalies.length})
              </div>
              {anomalies.length === 0 ? (
                <div className="text-xs text-slate-400">No statistical anomalies detected yet.</div>
              ) : (
                anomalies.slice(0, 5).map((a) => (
                  <div key={a.anomaly_id} className="p-2 rounded bg-slate-50 border border-slate-100 text-[11px]">
                    <div className="font-bold text-slate-800">
                      {a.entity}.{a.metric_name} · {a.severity.toUpperCase()} (z={a.deviation_score})
                    </div>
                    <div className="text-slate-600">{a.reason}</div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* 3. Investigation Report & Adaptive Defense Recommendations */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-white border border-slate-200 rounded-lg p-5 space-y-2">
              <div className="text-sm font-bold text-slate-800">Investigations ({investigations.length})</div>
              {activeReport && (
                <div className="p-2.5 rounded bg-slate-50 border border-slate-200 text-xs space-y-1">
                  <div className="font-bold text-slate-900">
                    {activeReport.title} · {activeReport.authoritative_severity.toUpperCase()} (Risk {activeReport.risk_score})
                  </div>
                  <div className="text-[11px] text-emerald-700 font-semibold">
                    Confirmed Facts: {(activeReport.confirmed_evidence || []).length}
                  </div>
                  <div className="text-[11px] text-indigo-700 font-semibold">
                    AI Hypotheses (Non-Authoritative): {(activeReport.ai_hypotheses || []).length}
                  </div>
                </div>
              )}
              {investigations.slice(0, 4).map((inv) => (
                <div key={inv.investigation_id} className="p-2 rounded border border-slate-100 text-[11px] flex justify-between">
                  <span className="font-semibold text-slate-800">{inv.title}</span>
                  <span className="font-mono text-slate-600">
                    {inv.authoritative_severity.toUpperCase()} · {inv.risk_score}
                  </span>
                </div>
              ))}
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-5 space-y-2">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-sm font-bold text-slate-800">
                  <ShieldCheck className="w-4 h-4 text-emerald-600" />
                  Adaptive Defense Recommendations ({recommendations.length})
                </div>
                {canOperate && (
                  <button
                    onClick={handleRecommendDefense}
                    disabled={loading}
                    className="px-2.5 py-1 rounded bg-emerald-700 text-white text-[11px] font-semibold"
                  >
                    Propose via DDPS
                  </button>
                )}
              </div>
              {recommendations.length === 0 ? (
                <div className="text-xs text-slate-400">No adaptive recommendations submitted yet.</div>
              ) : (
                recommendations.slice(0, 4).map((r) => (
                  <div key={r.recommendation_id} className="p-2 rounded bg-slate-50 border border-slate-100 text-[11px]">
                    <div className="font-bold text-slate-800">
                      DDPS:{r.ddps_allowed ? 'ALLOWED' : 'BLOCKED'} · Approval:{r.requires_human_approval ? 'REQUIRED' : 'NONE'} · FP:{r.false_positive_risk}
                    </div>
                    <div className="text-slate-600">{r.rationale}</div>
                  </div>
                ))
              )}
            </div>
          </div>

          {/* 4. Enterprise Multi-Tenant Governance, Durable Audit & Retention */}
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div className="bg-white border border-slate-200 rounded-lg p-5 space-y-2">
              <div className="text-sm font-bold text-slate-800">
                Enterprise Audit Explorer ({enterpriseAudit.length}) · Orgs ({orgs.length})
              </div>
              {!canViewAudit ? (
                <div className="text-xs text-slate-400">Audit explorer requires ANALYST or higher role.</div>
              ) : enterpriseAudit.length === 0 ? (
                <div className="text-xs text-slate-400">No enterprise audit events recorded for this tenant yet.</div>
              ) : (
                enterpriseAudit.slice(0, 5).map((ev) => (
                  <div key={ev.event_id} className="p-2 rounded bg-slate-50 border border-slate-100 text-[11px] flex justify-between">
                    <span className="font-semibold text-slate-800">
                      [{ev.tenant_id}] {ev.action}
                    </span>
                    <span className="font-mono text-slate-500">{ev.actor_username}</span>
                  </div>
                ))
              )}
            </div>

            <div className="bg-white border border-slate-200 rounded-lg p-5 space-y-2">
              <div className="text-sm font-bold text-slate-800">
                Tenant Retention Policies ({retentionPolicies.length})
              </div>
              {retentionPolicies.length === 0 ? (
                <div className="text-xs text-slate-400">No custom retention policies configured for this tenant.</div>
              ) : (
                retentionPolicies.map((p) => (
                  <div key={p.policy_id} className="p-2 rounded bg-slate-50 border border-slate-100 text-[11px] flex justify-between">
                    <span className="font-semibold text-slate-800">{p.resource_type}</span>
                    <span className="font-mono text-slate-600">
                      {p.retention_days}d · {p.legal_hold ? 'LEGAL HOLD' : 'ACTIVE'}
                    </span>
                  </div>
                ))
              )}
            </div>
          </div>

          <AutonomousIntelligencePanel
            selectedInvestigationId={activeReport?.investigation_id}
            userRole={user?.permissions?.includes('organization:manage') ? 'ADMIN' : 'ANALYST'}
          />
        </>
      )}
    </div>
  );
};
