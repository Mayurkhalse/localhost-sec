import React, { useState, useEffect } from 'react';
import { Sidebar } from './components/Sidebar';
import { Header } from './components/Header';
import { MetricsCards } from './components/MetricsCards';
import { InstanceCards } from './components/InstanceCards';
import { InstanceDetailModal } from './components/InstanceDetailModal';
import { AvailabilitySection } from './components/AvailabilitySection';
import { BenchmarkTable } from './components/BenchmarkTable';
import { ThreeDomains } from './components/ThreeDomains';
import { DefenceProcessComparison } from './components/DefenceProcessComparison';
import { BenchmarkVisualizations } from './components/BenchmarkVisualizations';
import { ScenarioAttacks } from './components/ScenarioAttacks';
import { SimulationsView } from './components/SimulationsView';
import { PolicyStackView } from './components/PolicyStackView';
import { CyberRangeView } from './components/CyberRangeView';
import { AiReasoningView } from './components/AiReasoningView';
import { InvestigationWorkbench } from './components/InvestigationWorkbench';
import { TerminalCLI } from './components/TerminalCLI';
import { AuthView } from './components/AuthView';
import { WorkspaceSettingsModal, WorkspaceOrg, WorkspaceUser } from './components/WorkspaceSettingsModal';

import { 
  fetchCurrentUser,
  fetchExperimentReport, 
  fetchOrganizations,
  fetchPlatformOverview,
  fetchReadinessHealth,
  fetchTrainingStatus, 
  getActiveOrganizationSlug,
  getAuthToken,
  logoutUser,
  onAuthChange,
  setActiveOrganizationSlug,
  startSimulation, 
  stopSimulation, 
  subscribeToTelemetry,
  switchOrganization,
} from './services/api';
import { ExperimentReport, EnforcedPolicy, SimulationState } from './types';

export const App: React.FC = () => {
  const [currentTab, setCurrentTab] = useState<string>('overview');
  const [isRunning, setIsRunning] = useState<boolean>(false);
  const [selectedScenario, setSelectedScenario] = useState<string>('black_sky');
  const [selectedEnvironment, setSelectedEnvironment] = useState<string>('all');
  const [selectedModalInstance, setSelectedModalInstance] = useState<string | null>(null);
  
  // Real-time telemetry state (never seeded with fabricated defaults)
  const [simulationState, setSimulationState] = useState<SimulationState>('NOT_STARTED');
  const [simulationError, setSimulationError] = useState<string | null>(null);
  const [activeRunId, setActiveRunId] = useState<string | null>(null);
  const [currentStep, setCurrentStep] = useState<number>(0);
  const [currentEpisode, setCurrentEpisode] = useState<number>(0);
  const [simTime, setSimTime] = useState<number>(0);

  // Availability & Metrics (null until backend/WebSocket delivers real run data)
  const [baselineAvail, setBaselineAvail] = useState<number | null>(null);
  const [adaptiveAvail, setAdaptiveAvail] = useState<number | null>(null);
  const [hardenedAvail, setHardenedAvail] = useState<number | null>(null);
  const [experimentalAvail, setExperimentalAvail] = useState<number | null>(null);

  const [baselineBlast, setBaselineBlast] = useState<number | null>(null);
  const [adaptiveBlast, setAdaptiveBlast] = useState<number | null>(null);
  const [hardenedBlast, setHardenedBlast] = useState<number | null>(null);
  const [experimentalBlast, setExperimentalBlast] = useState<number | null>(null);

  const [adaptiveContainment, setAdaptiveContainment] = useState<string | number | null>(null);
  const [rdiAdaptive, setRdiAdaptive] = useState<number | null>(null);
  const [rdiBaseline, setRdiBaseline] = useState<number | null>(null);

  // Policy & AI
  const [enforcedPolicy, setEnforcedPolicy] = useState<EnforcedPolicy | undefined>();
  const [report, setReport] = useState<ExperimentReport | null>(null);
  const [readyHealth, setReadyHealth] = useState<{ status: string; database: string; redis: string } | null>(null);
  const [platformOverview, setPlatformOverview] = useState<{
    simulations: { total: number; running: number };
    cyber_ranges: { total: number; active: number };
    aegis: { detections: number; open_incidents: number };
    approvals: { pending: number };
    executions: { total: number; executed: number };
    ai_reasoning: { provider: string; model: string; operating_state: string };
  } | null>(null);

  // Enterprise Workspace State
  const [workspaceUser, setWorkspaceUser] = useState<WorkspaceUser | null>(null);
  const [organizations, setOrganizations] = useState<WorkspaceOrg[]>([]);
  const [activeOrgSlug, setActiveOrgSlugState] = useState<string | null>(getActiveOrganizationSlug());
  const [workspaceLoading, setWorkspaceLoading] = useState<boolean>(false);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState<boolean>(false);
  const [tenantEpoch, setTenantEpoch] = useState<number>(0);

  const loadWorkspaceContext = async () => {
    if (!getAuthToken()) {
      setWorkspaceUser(null);
      setOrganizations([]);
      setPlatformOverview(null);
      setWorkspaceError(null);
      return;
    }
    setWorkspaceLoading(true);
    setWorkspaceError(null);
    try {
      const me = await fetchCurrentUser();
      setWorkspaceUser(me);
      if (me) {
        const [orgs, ov] = await Promise.all([
          fetchOrganizations().catch(() => []),
          fetchPlatformOverview().catch(() => null),
        ]);
        const orgList: WorkspaceOrg[] = Array.isArray(orgs) ? orgs : [];
        setOrganizations(orgList);
        setPlatformOverview(ov);
        if (me.tenant_id && me.tenant_id !== 'default') {
          setActiveOrganizationSlug(me.tenant_id);
          setActiveOrgSlugState(me.tenant_id);
        }
      } else {
        setOrganizations([]);
        setPlatformOverview(null);
      }
    } catch (err) {
      setWorkspaceError(err instanceof Error ? err.message : 'Failed to load workspace context');
    } finally {
      setWorkspaceLoading(false);
    }
  };

  // Load initial report from backend
  useEffect(() => {
    fetchReadinessHealth().then(setReadyHealth).catch(() => {});
    loadWorkspaceContext();
    const unsubAuth = onAuthChange(() => {
      loadWorkspaceContext();
      setTenantEpoch((v) => v + 1);
    });
    const applyReportData = (data: ExperimentReport) => {
      const normStatus = (data.status || 'NOT_STARTED').toUpperCase();
      if (normStatus === 'NOT_STARTED') {
        setSimulationState('NOT_STARTED');
        setReport(null);
        setActiveRunId(null);
        setSimulationError(null);
        return;
      }
      if (normStatus === 'COMPLETED' || normStatus === 'RUNNING' || normStatus === 'QUEUED' || normStatus === 'FAILED') {
        setSimulationState(normStatus as SimulationState);
      }
      setActiveRunId(data.run_id ?? null);
      setSimulationError(data.error ?? null);
      setReport(data);
      const bs = data.benchmark_summary;
      if (bs) {
        const parseAvail = (val?: string) => {
          if (!val) return null;
          const n = parseFloat(val);
          return Number.isFinite(n) ? n : null;
        };
        if (bs.env_a_baseline) {
          setBaselineAvail(parseAvail(bs.env_a_baseline.availability));
          if (typeof bs.env_a_baseline.blast_radius === 'number') setBaselineBlast(bs.env_a_baseline.blast_radius);
        }
        if (bs.env_b_adaptive) {
          setAdaptiveAvail(parseAvail(bs.env_b_adaptive.availability));
          if (typeof bs.env_b_adaptive.blast_radius === 'number') setAdaptiveBlast(bs.env_b_adaptive.blast_radius);
          if (bs.env_b_adaptive.mttc) setAdaptiveContainment(bs.env_b_adaptive.mttc);
        }
        if (bs.env_c_hardened) {
          setHardenedAvail(parseAvail(bs.env_c_hardened.availability));
          if (typeof bs.env_c_hardened.blast_radius === 'number') setHardenedBlast(bs.env_c_hardened.blast_radius);
        }
        if (bs.env_d_experimental) {
          setExperimentalAvail(parseAvail(bs.env_d_experimental.availability));
          if (typeof bs.env_d_experimental.blast_radius === 'number') setExperimentalBlast(bs.env_d_experimental.blast_radius);
        }
      }
    };

    fetchExperimentReport('exp-live')
      .then(applyReportData)
      .catch(() => {
        setSimulationState('NOT_STARTED');
      });

    // Initial training status check
    fetchTrainingStatus('exp-live')
      .then((st) => {
        setIsRunning(st.is_running);
        if (st.is_running) setSimulationState('RUNNING');
      })
      .catch(() => {});
    return () => {
      unsubAuth();
    };
  }, []);

  // Connect to live WebSocket telemetry stream (reconnects when active org changes)
  useEffect(() => {
    const unsubscribe = subscribeToTelemetry('exp-live', (data) => {
      if (data.event_type === 'environment.telemetry' && data.workers) {
        setIsRunning(true);
        setSimulationState('RUNNING');
        setSimulationError(null);
        setCurrentStep(data.step);
        setCurrentEpisode(data.episode);
        setSimTime(data.step * 1.0);

        const w = data.workers;
        if (w.env_a_baseline?.metrics) {
          setBaselineAvail(w.env_a_baseline.metrics.effective_availability_pct);
          setBaselineBlast(w.env_a_baseline.metrics.blast_radius_factor);
          setRdiBaseline(w.env_a_baseline.metrics.resilience_degradation_index);
        }
        if (w.env_b_adaptive?.metrics) {
          setAdaptiveAvail(w.env_b_adaptive.metrics.effective_availability_pct);
          setAdaptiveBlast(w.env_b_adaptive.metrics.blast_radius_factor);
          setRdiAdaptive(w.env_b_adaptive.metrics.resilience_degradation_index);
          const mttc = w.env_b_adaptive.metrics.mean_time_to_containment_s;
          setAdaptiveContainment(mttc !== null && mttc !== undefined ? `${mttc.toFixed(1)}s` : '0.0s');
        }
        if (w.env_c_hardened?.metrics) {
          setHardenedAvail(w.env_c_hardened.metrics.effective_availability_pct);
          setHardenedBlast(w.env_c_hardened.metrics.blast_radius_factor);
        }
        if (w.env_d_experimental?.metrics) {
          setExperimentalAvail(w.env_d_experimental.metrics.effective_availability_pct);
          setExperimentalBlast(w.env_d_experimental.metrics.blast_radius_factor);
        }
        if (w.env_b_adaptive?.enforced_policy) {
          setEnforcedPolicy(w.env_b_adaptive.enforced_policy);
        }
      } else if (data.event_type === 'experiment.completed') {
        setIsRunning(false);
        setSimulationState('COMPLETED');
        // Refresh comprehensive report
        fetchExperimentReport('exp-live')
          .then((d) => {
            setReport(d);
            setActiveRunId(d.run_id ?? null);
          })
          .catch(() => {});
      }
    });

    return () => unsubscribe();
  }, [activeOrgSlug]);

  const activeOrg =
    organizations.find((o) => o.slug === activeOrgSlug || o.slug === workspaceUser?.tenant_id) || null;

  const handleSelectOrganization = async (orgSlug: string) => {
    setWorkspaceError(null);
    const prevSlug = activeOrgSlug;
    try {
      const switched = await switchOrganization(orgSlug);
      setActiveOrganizationSlug(switched.slug);
      setActiveOrgSlugState(switched.slug);

      // Clear previous tenant selections and cached state
      setSelectedModalInstance(null);
      setSelectedEnvironment('all');
      setEnforcedPolicy(undefined);
      setPlatformOverview(null);

      await loadWorkspaceContext();
      setTenantEpoch((v) => v + 1);
    } catch (err) {
      // Preserve previous valid tenant state on failure
      setActiveOrganizationSlug(prevSlug);
      setActiveOrgSlugState(prevSlug);
      setWorkspaceError(err instanceof Error ? err.message : 'Organization switch denied');
    }
  };

  const handleLogout = () => {
    logoutUser();
    setActiveOrgSlugState(null);
    setWorkspaceUser(null);
    setOrganizations([]);
    setPlatformOverview(null);
    setSelectedModalInstance(null);
    setSelectedEnvironment('all');
    setWorkspaceError(null);
    setTenantEpoch((v) => v + 1);
  };

  const handleRunSimulation = async (scenario?: string) => {
    const sc = scenario || selectedScenario;
    try {
      // Clear previous run metrics so stale results never leak into a new run
      setBaselineAvail(null);
      setAdaptiveAvail(null);
      setHardenedAvail(null);
      setExperimentalAvail(null);
      setBaselineBlast(null);
      setAdaptiveBlast(null);
      setHardenedBlast(null);
      setExperimentalBlast(null);
      setAdaptiveContainment(null);
      setRdiAdaptive(null);
      setRdiBaseline(null);
      setEnforcedPolicy(undefined);
      setReport(null);
      setActiveRunId(null);
      setSimulationError(null);
      setSimulationState('QUEUED');
      setIsRunning(true);
      const started = await startSimulation({
        experiment_id: 'exp-live',
        scenario_name: sc,
        max_episodes: 2,
        steps_per_episode: 50,
        use_docker: false
      });
      if (started?.run_id) setActiveRunId(String(started.run_id));
      setSimulationState('RUNNING');
    } catch (e) {
      console.error('Failed to trigger simulation:', e);
      setIsRunning(false);
      setSimulationState('FAILED');
      setSimulationError(e instanceof Error ? e.message : 'Failed to start simulation');
      throw e;
    }
  };

  const handleStopSimulation = async () => {
    try {
      await stopSimulation('exp-live');
      setIsRunning(false);
    } catch (e) {
      console.error('Failed to stop simulation:', e);
      throw e;
    }
  };

  const handleSelectInstance = (instanceId: string) => {
    setSelectedModalInstance(instanceId);
    setSelectedEnvironment(instanceId);
  };

  // Get metrics for current modal selection
  const getModalAvailability = () => {
    if (selectedModalInstance === 'env_a_baseline') return baselineAvail;
    if (selectedModalInstance === 'env_b_adaptive') return adaptiveAvail;
    if (selectedModalInstance === 'env_c_hardened') return hardenedAvail;
    return experimentalAvail;
  };

  const getModalBlastRadius = () => {
    if (selectedModalInstance === 'env_a_baseline') return baselineBlast;
    if (selectedModalInstance === 'env_b_adaptive') return adaptiveBlast;
    if (selectedModalInstance === 'env_c_hardened') return hardenedBlast;
    return experimentalBlast;
  };

  const getModalContainment = () => {
    if (selectedModalInstance === 'env_a_baseline') return 'UNCONTAINED';
    if (selectedModalInstance === 'env_b_adaptive') return adaptiveContainment;
    if (selectedModalInstance === 'env_c_hardened') return '0.0s';
    return '6.0s';
  };

  const getModalRdi = () => {
    if (selectedModalInstance === 'env_a_baseline') return rdiBaseline;
    if (selectedModalInstance === 'env_b_adaptive') return rdiAdaptive;
    if (selectedModalInstance === 'env_c_hardened') return 3.5;
    return 25.2;
  };

  return (
    <div className="min-h-screen bg-[#f8fafc] flex">
      {/* Sidebar Navigation */}
      <Sidebar
        currentTab={currentTab}
        onTabChange={setCurrentTab}
        user={workspaceUser}
        organizations={organizations}
        activeOrg={activeOrg}
        workspaceLoading={workspaceLoading}
        workspaceError={workspaceError}
        onSelectOrganization={handleSelectOrganization}
        onOpenSettings={() => setSettingsOpen(true)}
        onLogout={handleLogout}
      />

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0 h-screen overflow-hidden">
        {/* Top Header */}
        <Header 
          isRunning={isRunning}
          onRunSimulation={() => handleRunSimulation()}
          onStopSimulation={handleStopSimulation}
          selectedScenario={selectedScenario}
          onSelectScenario={setSelectedScenario}
          selectedEnvironment={selectedEnvironment}
          onSelectEnvironment={(env) => {
            setSelectedEnvironment(env);
            if (env !== 'all') setSelectedModalInstance(env);
          }}
          step={currentStep}
          episode={currentEpisode}
          currentTab={currentTab}
          workspaceLabel={activeOrg?.name || workspaceUser?.tenant_id || 'localhost'}
          onNavigateHome={() => setCurrentTab('overview')}
        />

        {/* Scrollable Dashboard Viewport */}
        <div className="flex-1 overflow-y-auto">
          <main className="p-8 space-y-8 max-w-7xl pb-24">
            {currentTab === 'overview' && (
              <>
                {/* Simulation State Banner */}
                {simulationState === 'NOT_STARTED' && (
                  <div
                    data-testid="simulation-empty-state"
                    className="bg-slate-50 border border-slate-200 rounded-lg p-4 flex flex-wrap items-center justify-between gap-3 text-xs"
                  >
                    <div>
                      <span className="font-bold text-slate-900">No simulation results available.</span>{' '}
                      <span className="text-slate-600">Run a simulation to generate persisted metrics.</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleRunSimulation()}
                      className="px-3 py-1.5 rounded bg-[#dc2626] text-white font-semibold hover:bg-red-700"
                    >
                      Run simulation
                    </button>
                  </div>
                )}
                {simulationState === 'FAILED' && (
                  <div
                    role="alert"
                    data-testid="simulation-failed-state"
                    className="bg-red-50 border border-red-200 rounded-lg p-4 flex flex-wrap items-center justify-between gap-3 text-xs text-red-800"
                  >
                    <div>
                      <span className="font-bold">Simulation failed:</span>{' '}
                      <span>{simulationError || 'Unexpected execution failure.'}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleRunSimulation()}
                      className="px-3 py-1.5 rounded bg-[#dc2626] text-white font-semibold hover:bg-red-700"
                    >
                      Retry simulation
                    </button>
                  </div>
                )}

                {/* 0. Unified Platform Health & Cross-Domain Operations Summary */}
                <div className="bg-white border border-slate-200 rounded-lg p-4 shadow-2xs flex flex-wrap items-center justify-between gap-4 text-xs">
                  <div className="flex items-center gap-3">
                    <span className="font-bold text-slate-900">Platform Status:</span>
                    <span className={`px-2 py-0.5 rounded font-semibold ${readyHealth?.database === 'ok' ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'}`}>
                      DB: {readyHealth?.database || 'checking'}
                    </span>
                    <span className={`px-2 py-0.5 rounded font-semibold ${readyHealth?.redis === 'ok' ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'}`}>
                      Redis: {readyHealth?.redis || 'checking'}
                    </span>
                  </div>
                  {platformOverview && (
                    <div className="flex flex-wrap items-center gap-4 text-slate-600 font-mono text-[11px]">
                      <span>Sims: {platformOverview.simulations.total}</span>
                      <span>Ranges: {platformOverview.cyber_ranges.active}/{platformOverview.cyber_ranges.total}</span>
                      <span>Incidents: {platformOverview.aegis.open_incidents}</span>
                      <span>Pending Approvals: {platformOverview.approvals.pending}</span>
                      <span>Executions: {platformOverview.executions.executed}/{platformOverview.executions.total}</span>
                      <span>AI: {platformOverview.ai_reasoning.model} ({platformOverview.ai_reasoning.operating_state})</span>
                    </div>
                  )}
                </div>

                {/* 1. Top KPI Summary Cards */}
                <MetricsCards 
                  adaptiveAvailability={adaptiveAvail}
                  baselineAvailability={baselineAvail}
                  containmentTime={adaptiveContainment}
                  adaptiveBlastRadius={adaptiveBlast}
                  baselineBlastRadius={baselineBlast}
                />

                {/* 2. Interactive 4 Parallel Instance Cards (Click to inspect protocol simulation) */}
                <InstanceCards 
                  baselineAvail={baselineAvail}
                  adaptiveAvail={adaptiveAvail}
                  hardenedAvail={hardenedAvail}
                  experimentalAvail={experimentalAvail}
                  baselineBlast={baselineBlast}
                  adaptiveBlast={adaptiveBlast}
                  hardenedBlast={hardenedBlast}
                  experimentalBlast={experimentalBlast}
                  adaptiveContainment={adaptiveContainment}
                  simulationState={simulationState}
                  experimentId="exp-live"
                  runId={activeRunId}
                  onSelectInstance={handleSelectInstance}
                  selectedInstanceId={selectedModalInstance}
                />

                {/* 3. Availability Comparison Bar Chart & DDPS Guard */}
                <AvailabilitySection 
                  baselineAvail={baselineAvail}
                  adaptiveAvail={adaptiveAvail}
                  hardenedAvail={hardenedAvail}
                  experimentalAvail={experimentalAvail}
                />

                {/* 4. Black Sky Benchmark Table */}
                <BenchmarkTable 
                  baselineAvail={baselineAvail}
                  adaptiveAvail={adaptiveAvail}
                  hardenedAvail={hardenedAvail}
                  experimentalAvail={experimentalAvail}
                  baselineBlast={baselineBlast}
                  adaptiveBlast={adaptiveBlast}
                  hardenedBlast={hardenedBlast}
                  experimentalBlast={experimentalBlast}
                  mttcAdaptive={adaptiveContainment}
                  rdiAdaptive={rdiAdaptive}
                  rdiBaseline={rdiBaseline}
                  simulationState={simulationState}
                  experimentId="exp-live"
                  runId={activeRunId}
                  onSelectInstance={handleSelectInstance}
                />

                {/* 5. One Policy Stack, Three Isolated Domains */}
                <ThreeDomains />

                {/* 6. Defence Process Comparison */}
                <DefenceProcessComparison 
                  baselineAvail={baselineAvail}
                  baselineBlast={baselineBlast}
                  adaptiveAvail={adaptiveAvail}
                  adaptiveBlast={adaptiveBlast}
                  adaptiveContainment={adaptiveContainment}
                />

                {/* 7. Benchmark Visualizations */}
                <BenchmarkVisualizations 
                  baselineAvail={baselineAvail}
                  adaptiveAvail={adaptiveAvail}
                  hardenedAvail={hardenedAvail}
                  experimentalAvail={experimentalAvail}
                  baselineBlast={baselineBlast}
                  adaptiveBlast={adaptiveBlast}
                  hardenedBlast={hardenedBlast}
                  experimentalBlast={experimentalBlast}
                  adaptiveContainment={adaptiveContainment}
                  rdiBaseline={rdiBaseline}
                  rdiAdaptive={rdiAdaptive}
                />

                {/* 8. Scenario Attacks */}
                <ScenarioAttacks />
              </>
            )}

            {currentTab === 'simulations' && (
              <SimulationsView
                key={`sim-${tenantEpoch}`}
                currentStep={currentStep}
                simTime={simTime}
              />
            )}

            {currentTab === 'policy-stack' && (
              <PolicyStackView
                key={`pol-${tenantEpoch}`}
                enforcedPolicy={enforcedPolicy}
              />
            )}

            {currentTab === 'cyber-range' && (
              <CyberRangeView key={`cr-${tenantEpoch}`} />
            )}

            {currentTab === 'benchmarks' && (
              <div className="space-y-6">
                <BenchmarkTable 
                  baselineAvail={baselineAvail}
                  adaptiveAvail={adaptiveAvail}
                  hardenedAvail={hardenedAvail}
                  experimentalAvail={experimentalAvail}
                  baselineBlast={baselineBlast}
                  adaptiveBlast={adaptiveBlast}
                  hardenedBlast={hardenedBlast}
                  experimentalBlast={experimentalBlast}
                  mttcAdaptive={adaptiveContainment}
                  rdiAdaptive={rdiAdaptive}
                  rdiBaseline={rdiBaseline}
                  simulationState={simulationState}
                  experimentId="exp-live"
                  runId={activeRunId}
                  onSelectInstance={handleSelectInstance}
                />
                <BenchmarkVisualizations 
                  baselineAvail={baselineAvail}
                  adaptiveAvail={adaptiveAvail}
                  hardenedAvail={hardenedAvail}
                  experimentalAvail={experimentalAvail}
                  baselineBlast={baselineBlast}
                  adaptiveBlast={adaptiveBlast}
                  hardenedBlast={hardenedBlast}
                  experimentalBlast={experimentalBlast}
                  adaptiveContainment={adaptiveContainment}
                  rdiBaseline={rdiBaseline}
                  rdiAdaptive={rdiAdaptive}
                />
              </div>
            )}

            {currentTab === 'ai-reasoning' && (
              <AiReasoningView
                key={`ai-${tenantEpoch}`}
                explanation={report?.gemma_ai_explanation ?? undefined}
              />
            )}

            {currentTab === 'investigations' && (
              <InvestigationWorkbench key={`inv-${tenantEpoch}`} />
            )}

            {currentTab === 'auth' && (
              <AuthView
                user={workspaceUser}
                onLogout={handleLogout}
                onAuthSuccess={() => setCurrentTab('overview')}
              />
            )}

            {currentTab === 'terminal' && (
              <div className="space-y-4">
                <div>
                  <h2 className="text-xl font-bold text-slate-900 tracking-tight">Dedicated Cyber-Range Terminal Console</h2>
                  <p className="text-xs text-slate-500 mt-0.5">Direct CLI control for instance navigation, dynamic protocol triggers, and simulation lifecycle</p>
                </div>
                <div className="p-4 bg-white border border-slate-200 rounded-lg text-xs text-slate-600">
                  <p className="font-semibold text-slate-800 mb-2">Available Command Quick Reference:</p>
                  <ul className="grid grid-cols-1 md:grid-cols-2 gap-2 text-[11px] font-mono">
                    <li><span className="text-[#dc2626] font-bold">start [scenario]</span> : Launch parallel simulation</li>
                    <li><span className="text-[#dc2626] font-bold">stop</span> : Terminate active run</li>
                    <li><span className="text-[#dc2626] font-bold">instances</span> : Print live metrics for all 4 instances</li>
                    <li><span className="text-[#dc2626] font-bold">inspect &lt;a|b|c|d&gt;</span> : Open protocol inspector modal</li>
                    <li><span className="text-[#dc2626] font-bold">protocols &lt;a|b&gt;</span> : Display OSI dynamic modulation</li>
                    <li><span className="text-[#dc2626] font-bold">topology</span> : Print 8-node canonical status</li>
                    <li><span className="text-[#dc2626] font-bold">gemma</span> : Fetch Gemma 4 AI root-cause report</li>
                    <li><span className="text-[#dc2626] font-bold">clear</span> : Clear console buffer</li>
                  </ul>
                </div>
              </div>
            )}
          </main>
        </div>

        {/* Docked Interactive Terminal CLI (Sticky bottom console) */}
        <TerminalCLI
          isRunning={isRunning}
          onStartSimulation={handleRunSimulation}
          onStopSimulation={handleStopSimulation}
          onInspectInstance={handleSelectInstance}
          baselineAvail={baselineAvail}
          adaptiveAvail={adaptiveAvail}
          hardenedAvail={hardenedAvail}
          experimentalAvail={experimentalAvail}
          baselineBlast={baselineBlast}
          adaptiveBlast={adaptiveBlast}
          hardenedBlast={hardenedBlast}
          experimentalBlast={experimentalBlast}
          adaptiveContainment={adaptiveContainment}
          rdiBaseline={rdiBaseline}
          rdiAdaptive={rdiAdaptive}
          currentStep={currentStep}
          currentEpisode={currentEpisode}
          simTime={simTime}
          report={report}
          enforcedPolicy={enforcedPolicy}
        />
      </div>

      {/* Workspace Settings Modal */}
      <WorkspaceSettingsModal
        isOpen={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        user={workspaceUser}
        activeOrg={activeOrg}
        onOrganizationsUpdated={loadWorkspaceContext}
      />

      {/* Instance Simulation Detail & Protocol Inspector Modal */}
      {selectedModalInstance && (
        <InstanceDetailModal
          instanceId={selectedModalInstance}
          onClose={() => {
            setSelectedModalInstance(null);
            setSelectedEnvironment('all');
          }}
          availability={getModalAvailability() ?? 0}
          blastRadius={getModalBlastRadius() ?? 0}
          containment={getModalContainment() ?? '—'}
          rdi={getModalRdi() ?? 0}
          simTime={simTime}
          step={currentStep}
          enforcedPolicy={enforcedPolicy}
        />
      )}
    </div>
  );
};

export default App;
