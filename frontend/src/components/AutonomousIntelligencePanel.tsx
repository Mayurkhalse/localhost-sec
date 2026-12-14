import React, { useCallback, useEffect, useState } from 'react';
import {
  cancelAutonomousWorkflow,
  evaluateAdaptivePolicy,
  evaluateDefenseStrategies,
  fetchAdaptivePolicies,
  fetchAttackForecasts,
  fetchAutonomousWorkflows,
  fetchAutonomyPolicy,
  fetchStrategyEvaluations,
  generateAttackForecasts,
  promoteAdaptivePolicy,
  rollbackAdaptivePolicy,
  startAutonomousWorkflow,
  updateAutonomyPolicy,
} from '../services/api';

interface AutonomousIntelligencePanelProps {
  selectedIncidentId?: string;
  selectedInvestigationId?: string;
  userRole?: string;
}

export const AutonomousIntelligencePanel: React.FC<AutonomousIntelligencePanelProps> = ({
  selectedIncidentId,
  selectedInvestigationId,
  userRole = 'VIEWER',
}) => {
  const [policy, setPolicy] = useState<{
    max_autonomy_level: string;
    require_human_approval_for_execution: boolean;
    updated_by?: string;
  } | null>(null);
  const [selectedMaxLevel, setSelectedMaxLevel] = useState('REQUEST_APPROVAL');
  const [requestedWfLevel, setRequestedWfLevel] = useState('RECOMMEND');
  const [targetEntity, setTargetEntity] = useState('app_api');
  const [policyVersion, setPolicyVersion] = useState('adaptive-v1.1');

  const [forecasts, setForecasts] = useState<any[]>([]);
  const [strategies, setStrategies] = useState<any[]>([]);
  const [policies, setPolicies] = useState<any[]>([]);
  const [workflows, setWorkflows] = useState<any[]>([]);

  const [loading, setLoading] = useState(false);
  const [busyAction, setBusyAction] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [pol, fc, st, adPol, wf] = await Promise.all([
        fetchAutonomyPolicy(),
        fetchAttackForecasts(10),
        fetchStrategyEvaluations(10),
        fetchAdaptivePolicies(10),
        fetchAutonomousWorkflows(10),
      ]);
      setPolicy(pol);
      setSelectedMaxLevel(pol?.max_autonomy_level || 'REQUEST_APPROVAL');
      setForecasts(Array.isArray(fc) ? fc : []);
      setStrategies(Array.isArray(st) ? st : []);
      setPolicies(Array.isArray(adPol) ? adPol : []);
      setWorkflows(Array.isArray(wf) ? wf : []);
    } catch (err: any) {
      setError(err?.message || 'Failed to load autonomous intelligence data');
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const runAction = async (label: string, fn: () => Promise<void>) => {
    setBusyAction(label);
    setError(null);
    setStatusMsg(null);
    try {
      await fn();
      await loadAll();
    } catch (err: any) {
      setError(err?.message || `Action failed: ${label}`);
    } finally {
      setBusyAction(null);
    }
  };

  return (
    <div
      data-testid="autonomous-intelligence-panel"
      className="mt-6 rounded-xl border border-indigo-500/30 bg-slate-900/90 p-5 text-slate-100 shadow-lg"
    >
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 pb-4">
        <div>
          <h3 className="text-base font-semibold text-indigo-300">
            Autonomous Defense Intelligence (Sprint 11)
          </h3>
          <p className="text-xs text-slate-400">
            Evidence-grounded forecasting, DDPS strategy evaluation, offline policy gating, and durable investigation orchestration.
          </p>
        </div>
        <button
          type="button"
          onClick={loadAll}
          disabled={loading}
          className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
        >
          {loading ? 'Refreshing...' : 'Refresh Autonomous State'}
        </button>
      </div>

      {error && (
        <div
          role="alert"
          className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-rose-500/40 bg-rose-950/50 px-3 py-2 text-xs text-rose-200"
        >
          <span>{error}</span>
          <button
            type="button"
            onClick={loadAll}
            className="rounded bg-rose-700/70 px-2.5 py-1 text-xs font-medium text-white hover:bg-rose-600"
          >
            Retry
          </button>
        </div>
      )}

      {statusMsg && (
        <div className="mt-3 rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-3 py-2 text-xs text-emerald-200">
          {statusMsg}
        </div>
      )}

      {/* Autonomy Policy & Workflow Orchestrator */}
      <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
          <div className="flex items-center justify-between gap-2">
            <h4 className="text-sm font-semibold text-slate-200">Controlled Autonomy Ceiling</h4>
            <span className="rounded bg-indigo-950 px-2 py-0.5 text-[11px] font-medium text-indigo-300">
              {policy?.max_autonomy_level || 'REQUEST_APPROVAL'}
            </span>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Human approval required for execution:{' '}
            <strong className="text-emerald-300">
              {policy?.require_human_approval_for_execution !== false ? 'ENFORCED' : 'DISABLED'}
            </strong>
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <select
              aria-label="Max Autonomy Level"
              value={selectedMaxLevel}
              onChange={(e) => setSelectedMaxLevel(e.target.value)}
              className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="OBSERVE">OBSERVE</option>
              <option value="INVESTIGATE">INVESTIGATE</option>
              <option value="RECOMMEND">RECOMMEND</option>
              <option value="REQUEST_APPROVAL">REQUEST_APPROVAL</option>
              <option value="EXECUTE_APPROVED">EXECUTE_APPROVED</option>
            </select>
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() =>
                runAction('update-policy', async () => {
                  await updateAutonomyPolicy({
                    max_autonomy_level: selectedMaxLevel,
                    require_human_approval_for_execution: true,
                  });
                  setStatusMsg(`Autonomy ceiling updated to ${selectedMaxLevel}`);
                })
              }
              className="rounded bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-500 disabled:opacity-50"
            >
              Update Ceiling ({userRole})
            </button>
          </div>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
          <h4 className="text-sm font-semibold text-slate-200">Durable Investigation Orchestrator</h4>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <select
              aria-label="Workflow Autonomy Level"
              value={requestedWfLevel}
              onChange={(e) => setRequestedWfLevel(e.target.value)}
              className="rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
            >
              <option value="OBSERVE">OBSERVE</option>
              <option value="INVESTIGATE">INVESTIGATE</option>
              <option value="RECOMMEND">RECOMMEND</option>
              <option value="REQUEST_APPROVAL">REQUEST_APPROVAL</option>
            </select>
            <input
              type="text"
              aria-label="Target Entity"
              value={targetEntity}
              onChange={(e) => setTargetEntity(e.target.value)}
              placeholder="app_api"
              className="w-28 rounded border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100"
            />
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() =>
                runAction('start-workflow', async () => {
                  const wf = await startAutonomousWorkflow({
                    idempotency_key: `ui-wf-${Date.now()}`,
                    requested_level: requestedWfLevel,
                    incident_id: selectedIncidentId || undefined,
                    target_entity: targetEntity || 'app_api',
                    include_ai: false,
                  });
                  setStatusMsg(`Workflow ${wf.workflow_id?.slice(0, 8)} status: ${wf.status}`);
                })
              }
              className="rounded bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              Start Autonomous Workflow
            </button>
          </div>
          <div className="mt-3 max-h-36 space-y-1.5 overflow-y-auto">
            {workflows.length === 0 ? (
              <p className="text-xs text-slate-500">No autonomous workflows recorded yet.</p>
            ) : (
              workflows.slice(0, 4).map((wf) => (
                <div
                  key={wf.workflow_id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-slate-900 px-2.5 py-1.5 text-xs"
                >
                  <div>
                    <span className="font-mono text-slate-300">{wf.workflow_id?.slice(0, 8)}</span>
                    <span className="ml-2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-amber-300">
                      {wf.status}
                    </span>
                    <span className="ml-2 text-slate-400">{wf.autonomy_level}</span>
                  </div>
                  {wf.status !== 'CANCELLED' && wf.status !== 'EXECUTED' && (
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() =>
                        runAction(`cancel-${wf.workflow_id}`, async () => {
                          await cancelAutonomousWorkflow(wf.workflow_id);
                          setStatusMsg(`Workflow ${wf.workflow_id.slice(0, 8)} cancelled`);
                        })
                      }
                      className="rounded border border-rose-500/40 px-2 py-0.5 text-[11px] text-rose-300 hover:bg-rose-950"
                    >
                      Cancel
                    </button>
                  )}
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Attack Progression Forecasts & Defense Strategy Evaluations */}
      <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
        <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-sm font-semibold text-slate-200">Attack Progression Forecasts</h4>
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() =>
                runAction('generate-forecasts', async () => {
                  const res = await generateAttackForecasts({
                    incident_id: selectedIncidentId || undefined,
                    investigation_id: selectedInvestigationId || undefined,
                    horizon_hours: 24,
                  });
                  setStatusMsg(`Generated ${Array.isArray(res) ? res.length : 0} predicted attack forecasts`);
                })
              }
              className="rounded bg-cyan-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-cyan-500 disabled:opacity-50"
            >
              Generate Forecast
            </button>
          </div>
          <div className="mt-3 max-h-48 space-y-2 overflow-y-auto">
            {forecasts.length === 0 ? (
              <p className="text-xs text-slate-500">No forecasts yet. Generate to inspect predicted MITRE transitions.</p>
            ) : (
              forecasts.slice(0, 4).map((f) => (
                <div key={f.forecast_id} className="rounded border border-slate-800 bg-slate-900 p-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span className="font-semibold text-cyan-300">
                      {f.predicted_technique} · {f.predicted_tactic}
                    </span>
                    <span className="rounded bg-amber-950 px-1.5 py-0.5 text-[10px] font-semibold text-amber-300">
                      {f.epistemic_label || 'PREDICTED'} ({Math.round((f.confidence || 0) * 100)}%)
                    </span>
                  </div>
                  <p className="mt-1 text-slate-300">{f.explanation}</p>
                  {f.uncertainty_note && (
                    <p className="mt-1 text-[11px] text-slate-400">Uncertainty: {f.uncertainty_note}</p>
                  )}
                </div>
              ))
            )}
          </div>
        </div>

        <div className="rounded-lg border border-slate-800 bg-slate-950/60 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-sm font-semibold text-slate-200">Defense Strategy Evaluation</h4>
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() =>
                runAction('evaluate-strategies', async () => {
                  const res = await evaluateDefenseStrategies({
                    incident_id: selectedIncidentId || undefined,
                    investigation_id: selectedInvestigationId || undefined,
                  });
                  setStatusMsg(`Evaluated ${Array.isArray(res) ? res.length : 0} candidate defense strategies`);
                })
              }
              className="rounded bg-violet-600 px-2.5 py-1 text-xs font-medium text-white hover:bg-violet-500 disabled:opacity-50"
            >
              Evaluate Strategies
            </button>
          </div>
          <div className="mt-3 max-h-48 space-y-2 overflow-y-auto">
            {strategies.length === 0 ? (
              <p className="text-xs text-slate-500">No strategy evaluations yet.</p>
            ) : (
              strategies.slice(0, 4).map((s) => (
                <div key={s.evaluation_id} className="rounded border border-slate-800 bg-slate-900 p-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span className="font-semibold text-violet-300">{s.strategy_name}</span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                        s.ddps_allowed ? 'bg-emerald-950 text-emerald-300' : 'bg-rose-950 text-rose-300'
                      }`}
                    >
                      {s.ddps_allowed ? 'DDPS ALLOWED' : 'DDPS BLOCKED'}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-400">
                    Effectiveness: {Math.round((s.expected_effectiveness || 0) * 100)}% · Residual Risk:{' '}
                    {Math.round((s.residual_risk || 0) * 100)}% · Impact:{' '}
                    {Math.round((s.operational_impact || 0) * 100)}%
                  </p>
                  <p className="mt-1 text-slate-300">{s.rationale}</p>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Adaptive Policy Evaluation & Governance */}
      <div className="mt-4 rounded-lg border border-slate-800 bg-slate-950/60 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h4 className="text-sm font-semibold text-slate-200">Adaptive Policy Offline Evaluation &amp; Governance</h4>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              aria-label="Candidate Policy Version"
              value={policyVersion}
              onChange={(e) => setPolicyVersion(e.target.value)}
              className="w-36 rounded border border-slate-700 bg-slate-900 px-2.5 py-1 text-xs text-slate-100"
            />
            <button
              type="button"
              disabled={busyAction !== null}
              onClick={() =>
                runAction('evaluate-policy', async () => {
                  const res = await evaluateAdaptivePolicy({
                    policy_version: policyVersion || 'adaptive-v1.1',
                    baseline_version: 'baseline-v1',
                    evaluation_dataset: 'held_out_t1190_t1048',
                    candidate_policy: {
                      held_out_availability: 0.94,
                      simulated_error_rate: 0.04,
                    },
                  });
                  setStatusMsg(`Policy ${res.policy_version} evaluated: ${res.status}`);
                })
              }
              className="rounded bg-amber-600 px-3 py-1 text-xs font-medium text-white hover:bg-amber-500 disabled:opacity-50"
            >
              Evaluate Policy
            </button>
          </div>
        </div>
        <div className="mt-3 max-h-40 space-y-1.5 overflow-y-auto">
          {policies.length === 0 ? (
            <p className="text-xs text-slate-500">No adaptive policy evaluations recorded.</p>
          ) : (
            policies.slice(0, 4).map((p) => (
              <div
                key={p.policy_eval_id}
                className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-slate-900 px-3 py-2 text-xs"
              >
                <div>
                  <span className="font-semibold text-slate-200">{p.policy_version}</span>
                  <span className="ml-2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-cyan-300">
                    {p.status}
                  </span>
                  <span className="ml-2 text-slate-400">
                    DDPS: {p.ddps_passed ? 'PASS' : 'FAIL'} · Safety: {p.safety_passed ? 'PASS' : 'FAIL'}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  {p.status === 'EVALUATED' && (
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() =>
                        runAction(`promote-${p.policy_eval_id}`, async () => {
                          await promoteAdaptivePolicy(p.policy_eval_id);
                          setStatusMsg(`Promoted policy ${p.policy_version}`);
                        })
                      }
                      className="rounded bg-emerald-700 px-2 py-0.5 text-[11px] text-white hover:bg-emerald-600"
                    >
                      Promote
                    </button>
                  )}
                  {p.status === 'PROMOTED' && (
                    <button
                      type="button"
                      disabled={busyAction !== null}
                      onClick={() =>
                        runAction(`rollback-${p.policy_eval_id}`, async () => {
                          await rollbackAdaptivePolicy(p.policy_eval_id);
                          setStatusMsg(`Rolled back policy ${p.policy_version}`);
                        })
                      }
                      className="rounded bg-rose-700 px-2 py-0.5 text-[11px] text-white hover:bg-rose-600"
                    >
                      Rollback
                    </button>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
