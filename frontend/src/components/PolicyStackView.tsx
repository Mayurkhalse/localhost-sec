import React, { useEffect, useState } from 'react';
import { ShieldAlert, CheckCircle, Lock, Check, X } from 'lucide-react';
import { EnforcedPolicy } from '../types';
import {
  approveDefenseAction,
  fetchAegisDetections,
  fetchAegisIncidents,
  fetchCurrentUser,
  fetchMitreCoverage,
  fetchPendingApprovals,
  fetchPlatformAudit,
  fetchPlatformExecutions,
  lookupThreatIntel,
  rejectDefenseAction,
} from '../services/api';

interface PolicyStackViewProps {
  enforcedPolicy?: EnforcedPolicy;
}

export const PolicyStackView: React.FC<PolicyStackViewProps> = ({
  enforcedPolicy = {
    edge_rate_limit_level: 2,
    connection_limit_level: 2,
    app_quota_level: 1,
    auth_throttle_level: 2,
    app_concurrency_level: 1,
    segmentation_mode: 2,
    egress_limit_level: 1,
    workload_priority_level: 2,
  }
}) => {
  const [user, setUser] = useState<{ username: string; permissions: string[] } | null>(null);
  const [detections, setDetections] = useState<Array<{ detection_id: string; technique_id: string; detector_id: string; confidence: number }>>([]);
  const [incidents, setIncidents] = useState<Array<{ incident_id: string; technique_id: string; severity: string; status: string; summary: string; risk_score?: number; priority_tier?: string }>>([]);
  const [approvals, setApprovals] = useState<Array<{ approval_id: string; status: string; expires_at?: string | null; proposed_action: Record<string, number> }>>([]);
  const [executions, setExecutions] = useState<Array<{ execution_id: string; state: string; ddps_approved: boolean; created_at?: string }>>([]);
  const [auditLogs, setAuditLogs] = useState<Array<{ audit_id: string; actor_username?: string | null; from_status: string; to_status: string; reason?: string | null }>>([]);
  const [mitreCoverage, setMitreCoverage] = useState<Array<{ technique_id: string; name: string; tactic: string; coverage_status: string }>>([]);
  const [intelQuery, setIntelQuery] = useState('198.51.100.42');
  const [intelLoading, setIntelLoading] = useState(false);
  const [intelResult, setIntelResult] = useState<{ indicator: string; reputation: string; confidence: number; source: string; status?: string; detail: string } | null>(null);
  const [decisionReason, setDecisionReason] = useState('');
  const [aegisError, setAegisError] = useState<string | null>(null);

  const canDecide = Boolean(user?.permissions?.includes('approval:decide'));

  async function refreshAegisState() {
    try {
      const [det, inc, pend, execs, aud, mitre] = await Promise.all([
        fetchAegisDetections(),
        fetchAegisIncidents(),
        fetchPendingApprovals(),
        fetchPlatformExecutions(10, 0).catch(() => []),
        fetchPlatformAudit(10, 0).catch(() => []),
        fetchMitreCoverage().catch(() => []),
      ]);
      setDetections(det);
      setIncidents(inc);
      setApprovals(pend);
      setExecutions(execs);
      setAuditLogs(aud);
      setMitreCoverage(mitre);
      setAegisError(null);
    } catch {
      // Unauthenticated or backend offline
    }
  }

  async function handleIntelLookup() {
    const trimmed = intelQuery.trim();
    if (!trimmed) {
      setAegisError('Enter an indicator (IP, domain, or hash) before lookup.');
      return;
    }
    setIntelLoading(true);
    setAegisError(null);
    try {
      const res = await lookupThreatIntel(trimmed, trimmed.includes('.') && !/^\d/.test(trimmed) ? 'domain' : 'ip');
      setIntelResult(res);
    } catch (err) {
      setIntelResult(null);
      setAegisError(err instanceof Error ? err.message : 'Threat intel lookup failed');
    } finally {
      setIntelLoading(false);
    }
  }

  useEffect(() => {
    fetchCurrentUser().then((u) => {
      setUser(u);
      if (u) refreshAegisState();
    });
  }, []);

  async function handleDecision(approvalId: string, approve: boolean) {
    setAegisError(null);
    try {
      if (approve) {
        await approveDefenseAction(approvalId, decisionReason || 'Approved by operator');
      } else {
        await rejectDefenseAction(approvalId, decisionReason || 'Rejected by operator');
      }
      setDecisionReason('');
      await refreshAegisState();
    } catch (err: unknown) {
      setAegisError(err instanceof Error ? err.message : 'Approval decision failed');
    }
  }
  const controls = [
    { key: 'edge_rate_limit_level', name: 'Edge Rate Limit', desc: 'Ingress packet token-bucket refill rate', value: enforcedPolicy.edge_rate_limit_level },
    { key: 'connection_limit_level', name: 'Connection Ceiling', desc: 'Max concurrent TCP sessions per source IP', value: enforcedPolicy.connection_limit_level },
    { key: 'app_quota_level', name: 'App WAF Quota', desc: 'L7 proof-of-work challenge and route rate limit', value: enforcedPolicy.app_quota_level },
    { key: 'auth_throttle_level', name: 'Auth Throttling', desc: 'Authentication lockout and bcrypt compute limit', value: enforcedPolicy.auth_throttle_level },
    { key: 'app_concurrency_level', name: 'Worker Pool Concurrency', desc: 'Concurrency ceiling on microservice thread pool', value: enforcedPolicy.app_concurrency_level },
    { key: 'segmentation_mode', name: 'East-West Microsegmentation', desc: '0=Default, 1=Strict ACL, 2=Quarantine CI Runner', value: enforcedPolicy.segmentation_mode },
    { key: 'egress_limit_level', name: 'Data Egress Limit', desc: 'Ceiling on sensitive database egress bandwidth', value: enforcedPolicy.egress_limit_level },
    { key: 'workload_priority_level', name: 'SecOps Workload Priority', desc: 'CI/CD runner quota reservation for SecOps tasks', value: enforcedPolicy.workload_priority_level },
  ];

  const levelLabels = ['0: Baseline', '1: Moderate', '2: Strict'];

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-xl font-bold text-slate-900 tracking-tight">Dynamic Defensive Policy Stack (DDPS)</h2>
          <p className="text-xs text-slate-500 mt-0.5">Continuous multi-layer control modulation with hard security invariants (Ω)</p>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-xs font-bold px-3 py-1 bg-red-100 text-[#dc2626] rounded flex items-center gap-1.5">
            <Lock className="w-3.5 h-3.5" />
            Hard Invariants Ω Enforced
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {controls.map((ctrl) => (
          <div key={ctrl.key} className="bg-white border border-slate-200 rounded-lg p-5 shadow-2xs">
            <div className="flex items-center justify-between mb-1">
              <span className="text-xs font-bold text-slate-900">{ctrl.name}</span>
              <span className={`text-[10px] font-bold px-2 py-0.5 rounded ${
                ctrl.value === 2 ? 'bg-[#dc2626] text-white' : (ctrl.value === 1 ? 'bg-amber-100 text-amber-800' : 'bg-slate-100 text-slate-700')
              }`}>
                {levelLabels[ctrl.value]}
              </span>
            </div>
            <p className="text-[11px] text-slate-500 mb-3">{ctrl.desc}</p>

            {/* Level Selector Visualizer */}
            <div className="grid grid-cols-3 gap-2">
              {[0, 1, 2].map((lvl) => {
                const isActive = ctrl.value === lvl;
                return (
                  <div
                    key={lvl}
                    className={`text-center py-1.5 rounded text-[11px] font-semibold border transition-all ${
                      isActive 
                        ? (lvl === 2 ? 'bg-[#dc2626] text-white border-[#dc2626]' : 'bg-slate-800 text-white border-slate-800')
                        : 'bg-slate-50 text-slate-400 border-slate-200'
                    }`}
                  >
                    Level {lvl}
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </div>

      {/* Security Invariants Card */}
      <div className="bg-white border border-slate-200 rounded-lg p-6 shadow-2xs">
        <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider mb-4 flex items-center gap-2">
          <ShieldAlert className="w-4 h-4 text-[#dc2626]" />
          Mandatory Security Invariants (Omega Invariant Pipeline)
        </h3>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs text-slate-600">
          <div className="flex items-start gap-2.5 p-3 rounded bg-slate-50 border border-slate-100">
            <CheckCircle className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
            <div>
              <span className="font-bold text-slate-800">Ω1 &amp; Ω2: Zero Auth Bypass.</span>
              <p className="text-[11px] text-slate-500 mt-0.5">Authentication &amp; RBAC checks are never relaxed regardless of ingress load.</p>
            </div>
          </div>
          <div className="flex items-start gap-2.5 p-3 rounded bg-slate-50 border border-slate-100">
            <CheckCircle className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
            <div>
              <span className="font-bold text-slate-800">Ω3: Isolation Boundary.</span>
              <p className="text-[11px] text-slate-500 mt-0.5">Direct CI runner communication to database:5432 remains unconditionally blocked.</p>
            </div>
          </div>
        </div>
      </div>

      {/* AEGIS Detections, Incidents & Human Approval Queue */}
      <div className="bg-white border border-slate-200 rounded-lg p-6 shadow-2xs space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider">
            AEGIS Detections, Incidents &amp; Human Approval Queue
          </h3>
          {user && (
            <button onClick={refreshAegisState} className="text-xs px-2.5 py-1 rounded border border-slate-200 hover:bg-slate-50">
              Refresh
            </button>
          )}
        </div>

        {aegisError && <div className="text-xs text-red-600">{aegisError}</div>}

        {!user ? (
          <p className="text-xs text-slate-500">Sign in on the Cyber-range tab to view AEGIS detections, incidents, and pending approvals.</p>
        ) : (
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="space-y-2">
              <div className="text-[11px] font-bold text-slate-700">
                Incidents ({incidents.length}) · Detections ({detections.length})
              </div>
              {incidents.length === 0 ? (
                <div className="text-xs text-slate-400">No active incidents.</div>
              ) : (
                incidents.map((inc) => (
                  <div key={inc.incident_id} className="p-3 rounded border border-slate-200 text-xs">
                    <div className="font-bold text-slate-900">
                      {inc.technique_id} · {inc.severity.toUpperCase()} · {inc.status}
                      {inc.risk_score !== undefined && (
                        <span className="ml-2 font-mono text-[10px] px-1.5 py-0.5 rounded bg-slate-100 text-slate-700">
                          Risk {inc.risk_score} ({inc.priority_tier})
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] text-slate-600 mt-0.5">{inc.summary}</div>
                  </div>
                ))
              )}
            </div>

            <div className="space-y-2">
              <div className="text-[11px] font-bold text-slate-700">Pending Approvals ({approvals.length})</div>
              {canDecide && approvals.length > 0 && (
                <input
                  type="text"
                  placeholder="Decision reason"
                  value={decisionReason}
                  onChange={(e) => setDecisionReason(e.target.value)}
                  className="w-full border border-slate-200 rounded px-2.5 py-1 text-xs"
                />
              )}
              {approvals.length === 0 ? (
                <div className="text-xs text-slate-400">No pending defense approvals.</div>
              ) : (
                approvals.map((app) => (
                  <div key={app.approval_id} className="p-3 rounded border border-slate-200 text-xs space-y-2">
                    <div className="font-mono text-[11px] text-slate-700">
                      {app.approval_id.slice(0, 8)} · {app.status}
                    </div>
                    {canDecide && (
                      <div className="flex items-center gap-2">
                        <button
                          onClick={() => handleDecision(app.approval_id, true)}
                          className="px-2.5 py-1 rounded bg-emerald-600 text-white text-xs font-semibold flex items-center gap-1"
                        >
                          <Check className="w-3 h-3" />
                          Approve Action
                        </button>
                        <button
                          onClick={() => handleDecision(app.approval_id, false)}
                          className="px-2.5 py-1 rounded bg-red-600 text-white text-xs font-semibold flex items-center gap-1"
                        >
                          <X className="w-3 h-3" />
                          Reject Action
                        </button>
                      </div>
                    )}
                  </div>
                ))
              )}
            </div>

            <div className="md:col-span-2 grid grid-cols-1 md:grid-cols-2 gap-4 pt-3 border-t border-slate-100">
              <div className="space-y-1.5">
                <div className="text-[11px] font-bold text-slate-700">Recent Defense Executions ({executions.length})</div>
                {executions.length === 0 ? (
                  <div className="text-xs text-slate-400">No defense executions recorded yet.</div>
                ) : (
                  executions.slice(0, 5).map((ex) => (
                    <div key={ex.execution_id} className="p-2 rounded bg-slate-50 border border-slate-100 text-[11px] flex justify-between">
                      <span className="font-mono text-slate-700">{ex.execution_id.slice(0, 8)}</span>
                      <span className="font-semibold text-slate-800">
                        {ex.state} · DDPS:{ex.ddps_approved ? 'OK' : 'NO'}
                      </span>
                    </div>
                  ))
                )}
              </div>

              <div className="space-y-1.5">
                <div className="text-[11px] font-bold text-slate-700">Approval Audit Explorer ({auditLogs.length})</div>
                {auditLogs.length === 0 ? (
                  <div className="text-xs text-slate-400">No approval audit transitions recorded yet.</div>
                ) : (
                  auditLogs.slice(0, 5).map((a) => (
                    <div key={a.audit_id} className="p-2 rounded bg-slate-50 border border-slate-100 text-[11px]">
                      <span className="font-semibold text-slate-800">{a.actor_username || 'system'}</span>:{' '}
                      <span className="font-mono text-slate-600">
                        {a.from_status} → {a.to_status}
                      </span>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="md:col-span-2 grid grid-cols-1 md:grid-cols-2 gap-4 pt-3 border-t border-slate-100">
              <div className="space-y-2">
                <div className="text-[11px] font-bold text-slate-700">Threat Intelligence Lookup</div>
                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={intelQuery}
                    onChange={(e) => setIntelQuery(e.target.value)}
                    placeholder="IP, domain, or hash"
                    className="flex-1 border border-slate-200 rounded px-2.5 py-1 text-xs font-mono"
                  />
                  <button
                    onClick={handleIntelLookup}
                    disabled={intelLoading}
                    className="px-2.5 py-1 rounded bg-slate-900 text-white text-xs font-semibold disabled:opacity-50"
                  >
                    {intelLoading ? 'Checking...' : 'Lookup'}
                  </button>
                </div>
                {intelResult && (
                  <div
                    className={`p-2 rounded border text-[11px] space-y-0.5 ${
                      intelResult.status === 'error' || intelResult.source === 'external_error'
                        ? 'bg-amber-50 border-amber-300'
                        : 'bg-slate-50 border-slate-200'
                    }`}
                  >
                    <div className="font-bold text-slate-800">
                      {intelResult.indicator} · {intelResult.reputation.toUpperCase()} (conf {intelResult.confidence})
                      {intelResult.status && intelResult.status !== 'ok' ? ` · ${intelResult.status.toUpperCase()}` : ''}
                    </div>
                    <div className="text-slate-600">
                      Source: {intelResult.source} · {intelResult.detail}
                    </div>
                  </div>
                )}
              </div>

              <div className="space-y-1.5">
                <div className="text-[11px] font-bold text-slate-700">MITRE ATT&amp;CK Coverage ({mitreCoverage.length} techniques)</div>
                <div className="flex flex-wrap gap-1.5">
                  {mitreCoverage.map((m) => (
                    <span
                      key={m.technique_id}
                      className="px-2 py-0.5 rounded bg-emerald-50 border border-emerald-200 text-[10px] font-mono text-emerald-800"
                      title={`${m.name} (${m.tactic})`}
                    >
                      {m.technique_id}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
};

