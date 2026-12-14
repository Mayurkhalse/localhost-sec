import React, { useEffect, useRef, useState } from 'react';
import { Sparkles, Brain, CheckCircle2, AlertTriangle, ShieldCheck, Activity, Send, ThumbsUp, ThumbsDown, Loader2, RotateCcw } from 'lucide-react';
import { GemmaAIExplanation } from '../types';
import {
  AIReasoningRequestError,
  fetchAegisIncidents,
  fetchAIProviderHealth,
  fetchCurrentUser,
  fetchIncidentAIAnalyses,
  requestAIReasoning,
  submitAIFeedback,
  submitAIRecommendation,
} from '../services/api';

interface AiReasoningViewProps {
  explanation?: GemmaAIExplanation;
}

interface ReasoningSessionView {
  reasoning_id: string;
  incident_id: string;
  summary: string;
  validation_status: string;
  threat_assessment: {
    severity: string;
    confidence: number;
    calibrated_confidence: number;
    reasoning: string;
  };
  attack_analysis: {
    techniques: string[];
    attack_stage: string;
    observed_behaviors: string[];
  };
  evidence: Array<{
    evidence_id: string;
    source: string;
    observation: string;
    supports: string;
    verified: boolean;
  }>;
  uncertainties: string[];
  additional_data_required: string[];
  model_metadata: {
    provider: string;
    model: string;
    origin: string;
    operating_state: string;
    latency_ms?: number;
  };
  persisted_recommendations?: Array<{
    recommendation_id: string;
    action_type: string;
    target_level: number;
    risk: string;
    requires_approval: boolean;
    status: string;
    approval_id?: string | null;
    execution_id?: string | null;
  }>;
}

export const AiReasoningView: React.FC<AiReasoningViewProps> = ({ explanation }) => {
  const [user, setUser] = useState<{ username: string; permissions: string[] } | null>(null);
  const [providerHealth, setProviderHealth] = useState<{
    operating_state: string;
    provider: string;
    model: string;
    detail: string;
  } | null>(null);
  const [incidents, setIncidents] = useState<Array<{ incident_id: string; technique_id: string; severity: string; target_service: string }>>([]);
  const [selectedIncident, setSelectedIncident] = useState<string>('');
  const [activeReasoning, setActiveReasoning] = useState<ReasoningSessionView | null>(null);
  const [history, setHistory] = useState<ReasoningSessionView[]>([]);
  const [busy, setBusy] = useState(false);
  const [elapsedSec, setElapsedSec] = useState(0);
  const [lastOutcome, setLastOutcome] = useState<'AI_INFERENCE' | 'DETERMINISTIC_FALLBACK' | 'PROVIDER_ERROR' | 'TIMEOUT' | null>(null);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const inFlightRef = useRef(false);

  const canPropose = Boolean(user?.permissions?.includes('defense:propose'));

  const classifyReasoning = (r: ReasoningSessionView | null): 'AI_INFERENCE' | 'DETERMINISTIC_FALLBACK' | null => {
    if (!r) return null;
    const orig = (r.model_metadata?.origin || '').toUpperCase();
    const opState = (r.model_metadata?.operating_state || '').toUpperCase();
    if (orig.includes('FALLBACK') || opState.includes('FALLBACK')) return 'DETERMINISTIC_FALLBACK';
    return 'AI_INFERENCE';
  };

  useEffect(() => {
    fetchCurrentUser().then((u) => {
      setUser(u);
      if (u) {
        fetchAIProviderHealth().then(setProviderHealth).catch(() => {});
        fetchAegisIncidents()
          .then((incs) => {
            setIncidents(incs);
            if (incs.length > 0) {
              setSelectedIncident(incs[0].incident_id);
              fetchIncidentAIAnalyses(incs[0].incident_id)
                .then((h) => {
                  setHistory(h);
                  if (h.length > 0) setActiveReasoning(h[0]);
                })
                .catch(() => {});
            }
          })
          .catch(() => {});
      }
    });
  }, []);

  useEffect(() => {
    if (!busy) {
      setElapsedSec(0);
      return;
    }
    const id = window.setInterval(() => setElapsedSec((s) => s + 1), 1000);
    return () => window.clearInterval(id);
  }, [busy]);

  async function handleAnalyze() {
    if (!selectedIncident || inFlightRef.current) return;
    inFlightRef.current = true;
    setBusy(true);
    setElapsedSec(0);
    setErrorMsg(null);
    setStatusMsg(null);
    setLastOutcome(null);
    try {
      const res = await requestAIReasoning(selectedIncident);
      const hist = await fetchIncidentAIAnalyses(selectedIncident);
      const chosen = hist[0] || res;
      setHistory(hist);
      setActiveReasoning(chosen);
      setLastOutcome(classifyReasoning(chosen));
    } catch (err: unknown) {
      if (err instanceof AIReasoningRequestError) {
        if (err.outcome === 'TIMEOUT') setLastOutcome('TIMEOUT');
        else if (err.outcome === 'PROVIDER_ERROR') setLastOutcome('PROVIDER_ERROR');
        setErrorMsg(err.message);
      } else {
        setErrorMsg(err instanceof Error ? err.message : 'Failed to run AI reasoning');
      }
    } finally {
      inFlightRef.current = false;
      setBusy(false);
    }
  }

  async function handleSubmitRecommendation(recId: string) {
    if (!selectedIncident) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const sub = await submitAIRecommendation(selectedIncident, recId);
      setStatusMsg(`Recommendation submitted -> ${sub.defense_state} (Approval: ${sub.approval_status})`);
      const hist = await fetchIncidentAIAnalyses(selectedIncident);
      setHistory(hist);
      if (hist.length > 0) setActiveReasoning(hist[0]);
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to submit recommendation');
    } finally {
      setBusy(false);
    }
  }

  async function handleFeedback(helpful: boolean) {
    if (!activeReasoning?.reasoning_id) return;
    try {
      await submitAIFeedback(activeReasoning.reasoning_id, helpful, helpful);
      setStatusMsg('Reasoning feedback persisted.');
    } catch {
      setErrorMsg('Failed to record feedback.');
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-slate-900 tracking-tight">Domain C: AI Security Reasoning Engine</h2>
          <p className="text-xs text-slate-500 mt-0.5">
            Evidence-grounded MITRE ATT&amp;CK analysis, DDPS-validated defense recommendations &amp; explicit fallback status
          </p>
        </div>

        <div className="flex items-center gap-3">
          {providerHealth && (
            <span
              className={`text-xs font-mono font-bold px-3 py-1 rounded flex items-center gap-1.5 border ${
                providerHealth.operating_state === 'ONLINE'
                  ? 'bg-emerald-50 text-emerald-800 border-emerald-200'
                  : 'bg-amber-50 text-amber-800 border-amber-200'
              }`}
            >
              <Activity className="w-3.5 h-3.5" />
              Provider: {providerHealth.operating_state} ({providerHealth.provider}/{providerHealth.model})
            </span>
          )}
        </div>
      </div>

      {!user ? (
        <div className="bg-white border border-slate-200 rounded-lg p-6 text-xs text-slate-600">
          Sign in on the <span className="font-bold">Cyber-range</span> tab to inspect AEGIS incidents and run Domain C AI reasoning.
          {explanation && (
            <div className="mt-4 p-3 rounded bg-slate-50 border border-slate-200 text-slate-500">
              Latest Simulation Summary ({explanation.environment_id}): {explanation.incident_summary}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-5">
          {/* Incident Selector & Analyze Action */}
          <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-2xs flex flex-wrap items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <label className="text-xs font-bold text-slate-700">AEGIS Incident:</label>
              <select
                aria-label="Select Incident"
                value={selectedIncident}
                onChange={(e) => {
                  setSelectedIncident(e.target.value);
                  fetchIncidentAIAnalyses(e.target.value).then((h) => {
                    setHistory(h);
                    setActiveReasoning(h[0] || null);
                  });
                }}
                className="border border-slate-200 rounded px-3 py-1.5 text-xs font-mono"
              >
                {incidents.length === 0 && <option value="">No incidents available</option>}
                {incidents.map((inc) => (
                  <option key={inc.incident_id} value={inc.incident_id}>
                    {inc.technique_id} · {inc.severity.toUpperCase()} · {inc.target_service} ({inc.incident_id.slice(0, 8)})
                  </option>
                ))}
              </select>
            </div>

            {canPropose && (
              <button
                onClick={handleAnalyze}
                disabled={busy || !selectedIncident}
                data-testid="request-ai-reasoning-btn"
                className="px-4 py-1.5 rounded bg-[#dc2626] text-white text-xs font-bold hover:bg-red-700 flex items-center gap-1.5 disabled:opacity-50"
              >
                {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
                {busy ? `Analyzing (${elapsedSec}s)...` : 'Request AI Reasoning'}
              </button>
            )}
          </div>

          {busy && (
            <div
              data-testid="ai-reasoning-loading"
              className="p-3 rounded bg-slate-50 border border-slate-200 text-xs text-slate-700 flex items-center justify-between gap-2"
            >
              <div className="flex items-center gap-2">
                <Loader2 className="w-4 h-4 animate-spin text-[#dc2626]" />
                <span>
                  Analyzing incident <span className="font-mono font-semibold">{selectedIncident.slice(0, 8)}</span> ·{' '}
                  Building evidence context → Querying provider → Validating evidence &amp; DDPS
                </span>
              </div>
              <span className="font-mono text-[11px] text-slate-500">{elapsedSec}s elapsed</span>
            </div>
          )}

          {errorMsg && (
            <div
              role="alert"
              data-testid="ai-reasoning-error"
              className="p-3 rounded bg-red-50 border border-red-200 text-xs text-red-700 flex flex-wrap items-center justify-between gap-2"
            >
              <div>
                {lastOutcome && (
                  <span className="font-mono font-bold mr-2 px-1.5 py-0.5 rounded bg-red-100 text-red-800">
                    {lastOutcome}
                  </span>
                )}
                <span>{errorMsg}</span>
              </div>
              {canPropose && selectedIncident && (
                <button
                  type="button"
                  onClick={handleAnalyze}
                  className="px-2.5 py-1 rounded bg-red-700 text-white text-[11px] font-semibold flex items-center gap-1 hover:bg-red-800"
                >
                  <RotateCcw className="w-3 h-3" />
                  Retry
                </button>
              )}
            </div>
          )}
          {statusMsg && <div className="p-3 rounded bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">{statusMsg}</div>}

          {activeReasoning && (
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
              <div className="lg:col-span-2 space-y-4">
                {/* Threat Assessment & Origin Badge */}
                <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-2xs space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-xs font-bold text-slate-900 uppercase tracking-wider">
                      <Brain className="w-4 h-4 text-[#dc2626]" />
                      Threat Assessment &amp; Interpretation
                    </div>
                    <div className="flex items-center gap-2">
                      {(() => {
                        const cls = lastOutcome || classifyReasoning(activeReasoning);
                        return (
                          <span
                            data-testid="ai-execution-classification"
                            className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded ${
                              cls === 'DETERMINISTIC_FALLBACK'
                                ? 'bg-amber-100 text-amber-800'
                                : 'bg-emerald-100 text-emerald-800'
                            }`}
                          >
                            {cls === 'DETERMINISTIC_FALLBACK'
                              ? 'DETERMINISTIC_FALLBACK (AI provider unavailable)'
                              : cls || 'AI_INFERENCE'}
                          </span>
                        );
                      })()}
                      <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                        Origin: {activeReasoning.model_metadata.origin}
                      </span>
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded bg-red-100 text-[#dc2626]">
                        {activeReasoning.threat_assessment.severity} · Calibrated {(activeReasoning.threat_assessment.calibrated_confidence * 100).toFixed(0)}%
                      </span>
                    </div>
                  </div>
                  <p className="text-xs text-slate-800 font-medium">{activeReasoning.summary}</p>
                  <p className="text-xs text-slate-600">{activeReasoning.threat_assessment.reasoning}</p>
                  <div className="text-[11px] text-slate-500">
                    MITRE Techniques: <span className="font-mono font-bold">{activeReasoning.attack_analysis.techniques.join(', ') || 'None'}</span> · Stage: {activeReasoning.attack_analysis.attack_stage}
                  </div>
                </div>

                {/* Observed Evidence Explorer */}
                <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-2xs space-y-2">
                  <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider flex items-center gap-2">
                    <ShieldCheck className="w-4 h-4 text-emerald-600" />
                    Observed &amp; Grounded Evidence ({activeReasoning.validation_status})
                  </h3>
                  {activeReasoning.evidence.map((ev) => (
                    <div key={ev.evidence_id} className="p-2.5 rounded bg-slate-50 border border-slate-100 text-xs flex items-start justify-between gap-2">
                      <div>
                        <span className="font-mono text-[11px] text-slate-700">{ev.source}</span>: {ev.observation}
                      </div>
                      <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded ${ev.verified ? 'bg-emerald-100 text-emerald-800' : 'bg-amber-100 text-amber-800'}`}>
                        {ev.verified ? 'Verified' : 'Unverified'}
                      </span>
                    </div>
                  ))}
                  {activeReasoning.uncertainties.length > 0 && (
                    <div className="p-2.5 rounded bg-amber-50 border border-amber-200 text-xs text-amber-800 flex items-start gap-2">
                      <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                      <div>{activeReasoning.uncertainties.join(' | ')}</div>
                    </div>
                  )}
                </div>
              </div>

              {/* Proposed Defense Recommendations & Feedback */}
              <div className="space-y-4">
                <div className="bg-white border border-slate-200 rounded-lg p-5 shadow-2xs space-y-3">
                  <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider">
                    Proposed Defensive Actions (DDPS + Approval Gated)
                  </h3>
                  {(activeReasoning.persisted_recommendations || []).map((rec) => (
                    <div key={rec.recommendation_id} className="p-3 rounded border border-slate-200 text-xs space-y-2">
                      <div className="font-mono font-bold text-slate-900">
                        {rec.action_type} = {rec.target_level} ({rec.risk})
                      </div>
                      <div className="text-[11px] text-slate-500">Status: {rec.status}</div>
                      {canPropose && rec.status === 'PROPOSED' && (
                        <button
                          onClick={() => handleSubmitRecommendation(rec.recommendation_id)}
                          disabled={busy}
                          className="px-2.5 py-1 rounded bg-slate-900 text-white text-[11px] font-semibold flex items-center gap-1"
                        >
                          <Send className="w-3 h-3" />
                          Submit to DDPS &amp; Approval
                        </button>
                      )}
                    </div>
                  ))}

                  <div className="pt-2 border-t border-slate-100 flex items-center justify-between text-xs">
                    <span className="text-slate-500 flex items-center gap-1">
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
                      History ({history.length})
                    </span>
                    <div className="flex items-center gap-2">
                      <button onClick={() => handleFeedback(true)} className="p-1 rounded border border-slate-200 hover:bg-slate-50" title="Helpful">
                        <ThumbsUp className="w-3.5 h-3.5 text-emerald-600" />
                      </button>
                      <button onClick={() => handleFeedback(false)} className="p-1 rounded border border-slate-200 hover:bg-slate-50" title="Inaccurate">
                        <ThumbsDown className="w-3.5 h-3.5 text-red-600" />
                      </button>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
};
