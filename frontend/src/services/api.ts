import { ExperimentReport, TrainingStatus, LiveTelemetryMessage } from '../types';

export const API_BASE = '/api/v1';

export async function fetchTrainingStatus(experimentId: string = 'exp-live'): Promise<TrainingStatus> {
  const res = await fetch(`${API_BASE}/training/${experimentId}/status`);
  if (!res.ok) throw new Error('Failed to fetch training status');
  return res.json();
}

export async function startSimulation(params: {
  experiment_id?: string;
  scenario_name?: string;
  max_episodes?: number;
  steps_per_episode?: number;
  use_docker?: boolean;
}) {
  const res = await fetch(`${API_BASE}/training/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      experiment_id: params.experiment_id || 'exp-live',
      scenario_name: params.scenario_name || 'black_sky',
      max_episodes: params.max_episodes || 3,
      steps_per_episode: params.steps_per_episode || 100,
      use_docker: params.use_docker || false,
    }),
  });
  if (!res.ok) throw new Error('Failed to start simulation');
  return res.json();
}

export async function stopSimulation(experimentId: string = 'exp-live') {
  const res = await fetch(`${API_BASE}/training/${experimentId}/stop`, {
    method: 'POST',
  });
  if (!res.ok) throw new Error('Failed to stop simulation');
  return res.json();
}

export async function fetchExperimentReport(experimentId: string = 'exp-live'): Promise<ExperimentReport> {
  const res = await fetch(`${API_BASE}/experiments/${experimentId}/report`);
  if (!res.ok) throw new Error('Failed to fetch experiment report');
  return res.json();
}

export async function fetchEnvironments() {
  const res = await fetch(`${API_BASE}/environments`);
  if (!res.ok) throw new Error('Failed to fetch environments');
  return res.json();
}

export async function fetchScenarios() {
  const res = await fetch(`${API_BASE}/scenarios`);
  if (!res.ok) throw new Error('Failed to fetch scenarios');
  return res.json();
}

export function subscribeToTelemetry(
  experimentId: string,
  onMessage: (data: LiveTelemetryMessage) => void,
  onError?: (err: Event) => void
): () => void {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const wsUrl = `${protocol}//${window.location.host}/ws/v1/experiments/${experimentId}`;
  
  let ws: WebSocket | null = null;
  let isClosed = false;

  function connect() {
    if (isClosed) return;
    ws = new WebSocket(wsUrl);

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        onMessage(data);
      } catch (e) {
        console.error('Failed to parse WS telemetry:', e);
      }
    };

    ws.onerror = (e) => {
      if (onError) onError(e);
    };

    ws.onclose = () => {
      if (!isClosed) {
        // Auto-reconnect after 2s
        setTimeout(connect, 2000);
      }
    };
  }

  connect();

  return () => {
    isClosed = true;
    if (ws) ws.close();
  };
}

// ============================================================================
// Sprint 03.1: Auth, Cyber-Range Orchestration, AEGIS & Human Approvals
// ============================================================================

const TOKEN_STORAGE_KEY = 'bastionx_auth_token';

export function getAuthToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token: string | null): void {
  try {
    if (token) window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
    else window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  } catch {
    // Ignore storage errors in restricted environments
  }
}

function authHeaders(): Record<string, string> {
  const token = getAuthToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function loginUser(username: string, password: string) {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username, password }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Login failed' }));
    throw new Error(err.detail || 'Login failed');
  }
  const data = await res.json();
  setAuthToken(data.access_token);
  return data;
}

export async function fetchCurrentUser() {
  const res = await fetch(`${API_BASE}/auth/me`, { headers: authHeaders() });
  if (!res.ok) return null;
  return res.json();
}

export async function createCyberRange(name: string, scenarioName: string = 'black_sky') {
  const res = await fetch(`${API_BASE}/cyber-range/create`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ name, scenario_name: scenarioName, auto_start: true }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to create cyber-range' }));
    throw new Error(err.detail || 'Failed to create cyber-range');
  }
  return res.json();
}

export async function fetchCyberRange(rangeId: string) {
  const res = await fetch(`${API_BASE}/cyber-range/${rangeId}`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch cyber-range');
  return res.json();
}

export async function stopCyberRange(rangeId: string) {
  const res = await fetch(`${API_BASE}/cyber-range/${rangeId}/stop`, {
    method: 'POST',
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error('Failed to stop cyber-range');
  return res.json();
}

export async function deleteCyberRange(rangeId: string) {
  const res = await fetch(`${API_BASE}/cyber-range/${rangeId}`, {
    method: 'DELETE',
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error('Failed to clean up cyber-range');
  return res.json();
}

export async function fetchAegisDetections() {
  const res = await fetch(`${API_BASE}/aegis/detections`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Unauthorized or failed to fetch detections');
  return res.json();
}

export async function fetchAegisIncidents() {
  const res = await fetch(`${API_BASE}/aegis/incidents`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Unauthorized or failed to fetch incidents');
  return res.json();
}

export async function fetchPendingApprovals() {
  const res = await fetch(`${API_BASE}/approvals/pending`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Unauthorized or failed to fetch pending approvals');
  return res.json();
}

export async function approveDefenseAction(approvalId: string, reason: string = 'Approved via operator console') {
  const res = await fetch(`${API_BASE}/approvals/${approvalId}/approve`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ reason }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to approve action' }));
    throw new Error(err.detail || 'Failed to approve action');
  }
  return res.json();
}

export async function rejectDefenseAction(approvalId: string, reason: string = 'Rejected via operator console') {
  const res = await fetch(`${API_BASE}/approvals/${approvalId}/reject`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ reason }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to reject action' }));
    throw new Error(err.detail || 'Failed to reject action');
  }
  return res.json();
}

// ============================================================================
// Sprint 04: Domain C AI Security Reasoning
// ============================================================================

export async function fetchAIProviderHealth() {
  const res = await fetch(`${API_BASE}/ai/provider/health`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch AI provider health');
  return res.json();
}

export async function requestAIReasoning(incidentId: string) {
  const res = await fetch(`${API_BASE}/ai/reason`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ incident_id: incidentId }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to run AI reasoning' }));
    throw new Error(err.detail || 'Failed to run AI reasoning');
  }
  return res.json();
}

export async function fetchIncidentAIAnalyses(incidentId: string) {
  const res = await fetch(`${API_BASE}/ai/incidents/${incidentId}/analysis`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch incident AI analyses');
  return res.json();
}

export async function submitAIRecommendation(incidentId: string, recommendationId: string) {
  const res = await fetch(`${API_BASE}/ai/incidents/${incidentId}/recommendations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ recommendation_id: recommendationId }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to submit recommendation' }));
    throw new Error(err.detail || 'Failed to submit recommendation');
  }
  return res.json();
}

export async function submitAIFeedback(reasoningId: string, helpful: boolean, accurate: boolean, notes?: string) {
  const res = await fetch(`${API_BASE}/ai/feedback`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ reasoning_id: reasoningId, helpful, accurate, notes }),
  });
  if (!res.ok) throw new Error('Failed to submit feedback');
  return res.json();
}

// ============================================================================
// Sprint 05: Unified Platform Operations & Observability
// ============================================================================

export async function fetchReadinessHealth() {
  const res = await fetch(`${API_BASE}/health/ready`);
  return res.json();
}

export async function fetchDetailedHealth() {
  const hdrs = authHeaders();
  const res = await fetch(`${API_BASE}/health/detailed`, { headers: hdrs });
  if (res.status === 401 && hdrs.Authorization) setAuthToken(null);
  if (!res.ok) throw new Error('Failed to fetch detailed health');
  return res.json();
}

export async function fetchPlatformOverview() {
  const hdrs = authHeaders();
  const res = await fetch(`${API_BASE}/platform/overview`, { headers: hdrs });
  if (res.status === 401 && hdrs.Authorization) setAuthToken(null);
  if (!res.ok) throw new Error('Failed to fetch platform overview');
  return res.json();
}

export async function fetchSimulationsList() {
  const res = await fetch('/api/simulations');
  if (!res.ok) throw new Error('Failed to fetch simulations');
  return res.json();
}

export async function syncSimulationToAegis(runId: string) {
  const res = await fetch(`${API_BASE}/platform/simulations/${runId}/sync-aegis`, {
    method: 'POST',
    headers: authHeaders(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to sync simulation to AEGIS' }));
    throw new Error(err.detail || 'Failed to sync simulation to AEGIS');
  }
  return res.json();
}

export async function fetchPlatformExecutions(limit = 20, offset = 0, state?: string) {
  const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (state) qs.set('state', state);
  const res = await fetch(`${API_BASE}/platform/executions?${qs.toString()}`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch defense executions');
  return res.json();
}

export async function fetchPlatformAudit(limit = 30, offset = 0) {
  const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  const res = await fetch(`${API_BASE}/platform/audit?${qs.toString()}`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch audit logs');
  return res.json();
}

// ============================================================================
// Sprint 06: Advanced Detection, Threat Intelligence & MITRE Coverage
// ============================================================================

export async function lookupThreatIntel(indicator: string, indicatorType = 'ip') {
  const qs = new URLSearchParams({ indicator, indicator_type: indicatorType });
  const res = await fetch(`${API_BASE}/intelligence/lookup?${qs.toString()}`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Threat intel lookup failed');
  return res.json();
}

export async function fetchDetectionRules() {
  const res = await fetch(`${API_BASE}/intelligence/rules`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch detection rules');
  return res.json();
}

export async function fetchMitreCoverage() {
  const res = await fetch(`${API_BASE}/intelligence/mitre-coverage`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch MITRE coverage');
  return res.json();
}

