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

export type WsConnectionState = 'connected' | 'reconnecting' | 'disconnected' | 'degraded' | 'resynchronizing';

export function subscribeToTelemetry(
  experimentId: string,
  onMessage: (data: LiveTelemetryMessage) => void,
  onError?: (err: Event) => void,
  onStateChange?: (state: WsConnectionState) => void
): () => void {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  let ws: WebSocket | null = null;
  let isClosed = false;
  let reconnectAttempt = 0;
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  let lastEventTimestamp: string | null = null;
  const seenEventIds = new Set<string>();
  let activeOrgSnapshot = getActiveOrganizationSlug();

  function recordSeen(id: string): boolean {
    if (!id) return true;
    if (seenEventIds.has(id)) return false;
    seenEventIds.add(id);
    if (seenEventIds.size > 512) {
      const first = seenEventIds.values().next().value;
      if (first) seenEventIds.delete(first);
    }
    return true;
  }

  function buildWsUrl(): string {
    const params = new URLSearchParams();
    const tok = getAuthToken();
    const org = getActiveOrganizationSlug();
    if (tok) params.set('token', tok);
    if (org && org !== 'default') params.set('org_id', org);
    if (lastEventTimestamp) params.set('since', lastEventTimestamp);
    const qs = params.toString();
    return `${protocol}//${window.location.host}/ws/v1/experiments/${experimentId}${qs ? `?${qs}` : ''}`;
  }

  function connect() {
    if (isClosed) return;
    if (reconnectAttempt > 0) {
      onStateChange?.(lastEventTimestamp ? 'resynchronizing' : 'reconnecting');
    }
    ws = new WebSocket(buildWsUrl());

    ws.onopen = () => {
      reconnectAttempt = 0;
      onStateChange?.('connected');
    };

    ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);
        if (!data || typeof data !== 'object') return;
        const currentOrg = getActiveOrganizationSlug();
        if (currentOrg !== activeOrgSnapshot) {
          // Tenant switched; drop stale events and reconnect under new org scope
          seenEventIds.clear();
          lastEventTimestamp = null;
          activeOrgSnapshot = currentOrg;
          ws?.close();
          return;
        }
        if (data.event_type === 'websocket.heartbeat') return;
        if (data.event_type === 'websocket.connected') {
          onStateChange?.(data.degraded_mode ? 'degraded' : 'connected');
        }
        if (typeof data.event_id === 'string' && !recordSeen(data.event_id)) return;
        if (typeof data.timestamp === 'string') lastEventTimestamp = data.timestamp;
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
        onStateChange?.('reconnecting');
        const base = Math.min(15000, 1000 * Math.pow(2, reconnectAttempt));
        const jitter = Math.floor(Math.random() * 500);
        reconnectAttempt += 1;
        reconnectTimer = setTimeout(connect, base + jitter);
      } else {
        onStateChange?.('disconnected');
      }
    };
  }

  connect();

  const onAuthUpdate = () => {
    const currentOrg = getActiveOrganizationSlug();
    if (currentOrg !== activeOrgSnapshot) {
      seenEventIds.clear();
      lastEventTimestamp = null;
      activeOrgSnapshot = currentOrg;
      if (ws) ws.close();
    }
  };
  authListeners.add(onAuthUpdate);

  return () => {
    isClosed = true;
    authListeners.delete(onAuthUpdate);
    if (reconnectTimer) clearTimeout(reconnectTimer);
    if (ws) ws.close();
    onStateChange?.('disconnected');
  };
}

// ============================================================================
// Sprint 03.1: Auth, Cyber-Range Orchestration, AEGIS & Human Approvals
// ============================================================================

const TOKEN_STORAGE_KEY = 'bastionx_session_token';
const ORG_STORAGE_KEY = 'bastionx_active_org';

let inMemoryToken: string | null = null;
let inMemoryOrgSlug: string | null = null;
const authListeners = new Set<() => void>();

function notifyAuthListeners(): void {
  authListeners.forEach((cb) => {
    try {
      cb();
    } catch {
      // Ignore subscriber errors
    }
  });
}

export function onAuthChange(cb: () => void): () => void {
  authListeners.add(cb);
  return () => authListeners.delete(cb);
}

export function getAuthToken(): string | null {
  if (inMemoryToken) return inMemoryToken;
  try {
    inMemoryToken = window.sessionStorage.getItem(TOKEN_STORAGE_KEY);
    return inMemoryToken;
  } catch {
    return null;
  }
}

export function setAuthToken(token: string | null): void {
  inMemoryToken = token;
  try {
    if (token) window.sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
    else {
      window.sessionStorage.removeItem(TOKEN_STORAGE_KEY);
      inMemoryOrgSlug = null;
      window.sessionStorage.removeItem(ORG_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors in restricted environments
  }
  notifyAuthListeners();
}

export function getActiveOrganizationSlug(): string | null {
  if (inMemoryOrgSlug) return inMemoryOrgSlug;
  try {
    inMemoryOrgSlug = window.sessionStorage.getItem(ORG_STORAGE_KEY);
    return inMemoryOrgSlug;
  } catch {
    return null;
  }
}

export function setActiveOrganizationSlug(slug: string | null): void {
  const norm = slug && slug.trim() && slug.trim() !== 'default' ? slug.trim() : null;
  inMemoryOrgSlug = norm;
  try {
    if (norm) window.sessionStorage.setItem(ORG_STORAGE_KEY, norm);
    else window.sessionStorage.removeItem(ORG_STORAGE_KEY);
  } catch {
    // Ignore storage errors
  }
}

export function logoutUser(): void {
  setAuthToken(null);
}

function authHeaders(): Record<string, string> {
  const headers: Record<string, string> = {};
  const token = getAuthToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const org = getActiveOrganizationSlug();
  if (org) headers['X-Organization-ID'] = org;
  return headers;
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

export async function registerUser(
  username: string,
  email: string,
  password: string,
  role: string = 'VIEWER',
  bootstrapSecret?: string
) {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  if (bootstrapSecret && bootstrapSecret.trim()) {
    headers['X-Bootstrap-Secret'] = bootstrapSecret.trim();
  }
  const res = await fetch(`${API_BASE}/auth/register`, {
    method: 'POST',
    headers,
    body: JSON.stringify({ username, email, password, role }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Registration failed' }));
    throw new Error(err.detail || 'Registration failed');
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

export async function fetchLiveTopology(environmentId: string = 'env_b_adaptive') {
  const res = await fetch(`${API_BASE}/environments/topology?environment_id=${encodeURIComponent(environmentId)}`);
  if (!res.ok) throw new Error('Failed to fetch live topology');
  return res.json();
}

export async function fetchInstanceTrace(environmentId: string) {
  const res = await fetch(`${API_BASE}/environments/${encodeURIComponent(environmentId)}/trace`);
  if (!res.ok) throw new Error('Failed to fetch instance trace');
  return res.json();
}

export async function fetchCurrentPolicy() {
  const res = await fetch(`${API_BASE}/policy/current`);
  if (!res.ok) throw new Error('Failed to fetch current policy');
  return res.json();
}

export async function fetchAegisIncidents() {
  const res = await fetch(`${API_BASE}/aegis/incidents`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Unauthorized or failed to fetch incidents');
  return res.json();
}

export async function sendAegisTelemetry(payload: {
  source_id: string;
  source_service: string;
  target_service: string;
  event_type: string;
  metrics: Record<string, unknown>;
}) {
  const res = await fetch(`${API_BASE}/aegis/telemetry`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to ingest custom telemetry' }));
    throw new Error(err.detail || 'Failed to ingest custom telemetry');
  }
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

export class AIReasoningRequestError extends Error {
  outcome: 'TIMEOUT' | 'PROVIDER_ERROR' | 'ERROR';
  status?: number;
  constructor(message: string, outcome: 'TIMEOUT' | 'PROVIDER_ERROR' | 'ERROR', status?: number) {
    super(message);
    this.name = 'AIReasoningRequestError';
    this.outcome = outcome;
    this.status = status;
  }
}

export async function requestAIReasoning(incidentId: string, timeoutMs: number = 95_000) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const res = await fetch(`${API_BASE}/ai/reason`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...authHeaders() },
      body: JSON.stringify({ incident_id: incidentId }),
      signal: controller.signal,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'Failed to run AI reasoning' }));
      const outcome = res.status === 503 || res.status === 504 ? 'PROVIDER_ERROR' : 'ERROR';
      throw new AIReasoningRequestError(err.detail || 'Failed to run AI reasoning', outcome, res.status);
    }
    return res.json();
  } catch (err: unknown) {
    if (err instanceof AIReasoningRequestError) throw err;
    if (err instanceof DOMException && err.name === 'AbortError') {
      throw new AIReasoningRequestError(
        `AI reasoning request timed out after ${Math.round(timeoutMs / 1000)}s while waiting for provider response.`,
        'TIMEOUT',
      );
    }
    throw new AIReasoningRequestError(
      err instanceof Error ? err.message : 'Failed to run AI reasoning',
      'ERROR',
    );
  } finally {
    window.clearTimeout(timer);
  }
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

// ============================================================================
// Sprint 07: Threat Hunting, Attack Graph, Anomalies & Investigations
// ============================================================================

export async function createHunt(huntType: string, querySpec: Record<string, unknown>, scopeId?: string) {
  const res = await fetch(`${API_BASE}/hunting/hunts`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ hunt_type: huntType, query_spec: querySpec, scope_id: scopeId }),
  });
  if (!res.ok) throw new Error('Failed to create hunt');
  return res.json();
}

export async function executeHunt(huntId: string) {
  const res = await fetch(`${API_BASE}/hunting/hunts/${huntId}/execute`, {
    method: 'POST',
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error('Failed to execute hunt');
  return res.json();
}

export async function fetchHunts() {
  const res = await fetch(`${API_BASE}/hunting/hunts`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch hunts');
  return res.json();
}

export async function buildAttackGraph(payload: { scope_id?: string; incident_id?: string; source_id?: string; max_depth?: number }) {
  const res = await fetch(`${API_BASE}/attack-graph/build`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to build attack graph');
  return res.json();
}

export async function runInvestigation(payload: { title: string; target_entity: string; incident_id?: string; scope_id?: string; include_ai?: boolean }) {
  const res = await fetch(`${API_BASE}/investigations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to run investigation');
  return res.json();
}

export async function fetchInvestigations() {
  const res = await fetch(`${API_BASE}/investigations`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch investigations');
  return res.json();
}

export async function fetchBehavioralAnomalies() {
  const res = await fetch(`${API_BASE}/aegis/anomalies`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch behavioral anomalies');
  return res.json();
}

export async function recommendAdaptiveDefense(payload: { incident_id?: string; investigation_id?: string; submit_for_approval?: boolean }) {
  const res = await fetch(`${API_BASE}/aegis/adaptive-defense/recommend`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to recommend adaptive defense');
  return res.json();
}

export async function fetchAdaptiveRecommendations() {
  const res = await fetch(`${API_BASE}/aegis/adaptive-defense/recommendations`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch adaptive recommendations');
  return res.json();
}

// ============================================================================
// Sprint 08: Enterprise Multi-Tenancy, Durable Audit & Retention Governance
// ============================================================================

export async function fetchOrganizations() {
  const res = await fetch(`${API_BASE}/enterprise/orgs`, { headers: authHeaders() });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to fetch organizations' }));
    throw new Error(err.detail || 'Failed to fetch organizations');
  }
  return res.json();
}

export async function switchOrganization(orgIdOrSlug: string) {
  const res = await fetch(`${API_BASE}/enterprise/orgs/switch`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ org_id: orgIdOrSlug }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Organization switch denied' }));
    throw new Error(err.detail || 'Organization switch denied');
  }
  return res.json();
}

export async function createOrganization(slug: string, name: string) {
  const res = await fetch(`${API_BASE}/enterprise/orgs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ slug, name }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to create organization' }));
    throw new Error(err.detail || 'Failed to create organization');
  }
  return res.json();
}

export async function fetchOrganizationMembers(orgSlug: string) {
  const res = await fetch(`${API_BASE}/enterprise/orgs/${encodeURIComponent(orgSlug)}/members`, {
    headers: authHeaders(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to fetch organization members' }));
    throw new Error(err.detail || 'Failed to fetch organization members');
  }
  return res.json();
}

export async function addOrganizationMember(orgSlug: string, username: string, roleName: string) {
  const res = await fetch(`${API_BASE}/enterprise/orgs/${encodeURIComponent(orgSlug)}/members`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ username, role_name: roleName }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: 'Failed to update organization member' }));
    throw new Error(err.detail || 'Failed to update organization member');
  }
  return res.json();
}

export async function fetchEnterpriseAudit(limit = 20) {
  const res = await fetch(`${API_BASE}/enterprise/audit?limit=${limit}`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch enterprise audit log');
  return res.json();
}

export async function fetchRetentionPolicies() {
  const res = await fetch(`${API_BASE}/enterprise/retention/policies`, { headers: authHeaders() });
  if (!res.ok) throw new Error('Failed to fetch retention policies');
  return res.json();
}

export async function collaborateOnInvestigation(
  investigationId: string,
  payload: { owner_username?: string; assigned_analysts?: string[]; priority?: string; note?: string; status?: string },
) {
  const res = await fetch(`${API_BASE}/investigations/${investigationId}/collaborate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to update investigation collaboration');
  return res.json();
}

// =========================================================================
// Sprint 11: Advanced Autonomous Defense Intelligence API
// =========================================================================

export async function fetchAutonomyPolicy() {
  const res = await fetch(`${API_BASE}/autonomous/autonomy-policy`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch autonomy policy');
  return res.json();
}

export async function updateAutonomyPolicy(payload: {
  max_autonomy_level: string;
  require_human_approval_for_execution: boolean;
}) {
  const res = await fetch(`${API_BASE}/autonomous/autonomy-policy`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Failed to update autonomy policy');
  }
  return res.json();
}

export async function generateAttackForecasts(payload: {
  incident_id?: string;
  investigation_id?: string;
  horizon_hours?: number;
}) {
  const res = await fetch(`${API_BASE}/autonomous/forecasts/generate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ horizon_hours: 24, ...payload }),
  });
  if (!res.ok) throw new Error('Failed to generate attack forecasts');
  return res.json();
}

export async function fetchAttackForecasts(limit = 25) {
  const res = await fetch(`${API_BASE}/autonomous/forecasts?limit=${limit}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch attack forecasts');
  return res.json();
}

export async function evaluateDefenseStrategies(payload: {
  incident_id?: string;
  investigation_id?: string;
}) {
  const res = await fetch(`${API_BASE}/autonomous/strategies/evaluate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to evaluate defense strategies');
  return res.json();
}

export async function fetchStrategyEvaluations(limit = 25) {
  const res = await fetch(`${API_BASE}/autonomous/strategies?limit=${limit}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch strategy evaluations');
  return res.json();
}

export async function evaluateAdaptivePolicy(payload: {
  policy_version: string;
  baseline_version?: string;
  evaluation_dataset?: string;
  candidate_policy: Record<string, unknown>;
}) {
  const res = await fetch(`${API_BASE}/autonomous/policies/evaluate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('Failed to evaluate adaptive policy');
  return res.json();
}

export async function promoteAdaptivePolicy(policyEvalId: string) {
  const res = await fetch(`${API_BASE}/autonomous/policies/${policyEvalId}/promote`, {
    method: 'POST',
    headers: authHeaders(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Failed to promote adaptive policy');
  }
  return res.json();
}

export async function rollbackAdaptivePolicy(policyEvalId: string) {
  const res = await fetch(`${API_BASE}/autonomous/policies/${policyEvalId}/rollback`, {
    method: 'POST',
    headers: authHeaders(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Failed to rollback adaptive policy');
  }
  return res.json();
}

export async function fetchAdaptivePolicies(limit = 25) {
  const res = await fetch(`${API_BASE}/autonomous/policies?limit=${limit}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch adaptive policies');
  return res.json();
}

export async function startAutonomousWorkflow(payload: {
  idempotency_key: string;
  requested_level?: string;
  incident_id?: string;
  target_entity?: string;
  include_ai?: boolean;
}) {
  const res = await fetch(`${API_BASE}/autonomous/workflows`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ requested_level: 'RECOMMEND', target_entity: 'app_api', include_ai: false, ...payload }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Failed to start autonomous workflow');
  }
  return res.json();
}

export async function fetchAutonomousWorkflows(limit = 25) {
  const res = await fetch(`${API_BASE}/autonomous/workflows?limit=${limit}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new Error('Failed to fetch autonomous workflows');
  return res.json();
}

export async function cancelAutonomousWorkflow(workflowId: string) {
  const res = await fetch(`${API_BASE}/autonomous/workflows/${workflowId}/cancel`, {
    method: 'POST',
    headers: authHeaders(),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Failed to cancel autonomous workflow');
  }
  return res.json();
}

export async function explainAutonomousIncident(incidentId: string) {
  const res = await fetch(`${API_BASE}/autonomous/explain`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...authHeaders() },
    body: JSON.stringify({ incident_id: incidentId }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || 'Failed to explain autonomous incident');
  }
  return res.json();
}
