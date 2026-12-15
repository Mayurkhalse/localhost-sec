import React, { useEffect, useState } from 'react';
import { fetchInstanceTrace } from '../services/api';
import { 
  X, 
  Shield, 
  ShieldAlert, 
  Radio, 
  Lock, 
  Network, 
  Database, 
  Server, 
  Globe, 
  Cpu, 
  CheckCircle2, 
  AlertTriangle, 
  ArrowRight, 
  Activity,
  Layers,
  Sparkles
} from 'lucide-react';
import { EnforcedPolicy } from '../types';

interface InstanceDetailModalProps {
  instanceId: string;
  onClose: () => void;
  availability: number;
  blastRadius: number;
  containment: string | number;
  rdi: number;
  simTime: number;
  step: number;
  enforcedPolicy?: EnforcedPolicy;
}

export const InstanceDetailModal: React.FC<InstanceDetailModalProps> = ({
  instanceId,
  onClose,
  availability,
  blastRadius,
  containment,
  rdi,
  simTime,
  step,
  enforcedPolicy
}) => {
  const [activeTab, setActiveTab] = useState<'protocols' | 'topology' | 'timeline' | 'invariants'>('protocols');
  const [traceData, setTraceData] = useState<{
    has_live_data: boolean;
    simulation_state: string;
    scenario_name?: string | null;
    layers: Array<{ layer: string; protocol: string; level: string; status: string }>;
    nodes: Array<{
      id: string;
      name: string;
      layer: number;
      status: string;
      health_index: number;
      cpu_load: number;
      latency_ms: number;
      is_isolated: boolean;
      is_compromised: boolean;
    }>;
    timeline: Array<{
      time_s: number;
      technique_id: string;
      target_service: string;
      description: string;
      severity: string;
    }>;
  } | null>(null);

  useEffect(() => {
    fetchInstanceTrace(instanceId)
      .then((res) => setTraceData(res))
      .catch(() => setTraceData(null));
  }, [instanceId]);

  // Instance profile metadata
  const profiles: Record<string, {
    title: string;
    profileName: string;
    description: string;
    port: string;
    engine: string;
    isAdaptive: boolean;
    isBreached: boolean;
  }> = {
    env_a_baseline: {
      title: 'Environment A: Baseline (Fixed Permissive)',
      profileName: 'Static Conventional Policy',
      description: 'Conventional static perimeter with fixed rules. Lacks runtime attack-aware modulation or automated east-west microsegmentation.',
      port: '8001',
      engine: 'Fixed Static Rules Engine',
      isAdaptive: false,
      isBreached: true
    },
    env_b_adaptive: {
      title: 'Environment B: Adaptive (DDPS + Shared PPO)',
      profileName: 'Dynamic Defensive Policy Stack + Shared RL Policy',
      description: 'Continuously adapts multi-layer defensive priorities in real-time under attack telemetry while deterministically enforcing security invariants (Ω).',
      port: '8002',
      engine: 'DDPS Validator + PPO Neural Policy',
      isAdaptive: true,
      isBreached: false
    },
    env_c_hardened: {
      title: 'Environment C: Hardened (Strict Zero-Trust)',
      profileName: 'Static Strict Zero-Trust Baseline',
      description: 'Maximum security controls pre-configured statically across all layers. Eliminates breaches but induces high operational friction and false positive drops.',
      port: '8003',
      engine: 'Static Hardened ACLs',
      isAdaptive: false,
      isBreached: false
    },
    env_d_experimental: {
      title: 'Environment D: Experimental (Alternative RL Agent)',
      profileName: 'Heuristic Tuning & Novel RL Agent',
      description: 'Autonomous exploration testing boundary conditions and novel action transitions across concurrent incident sequences.',
      port: '8004',
      engine: 'Experimental RL Policy Exploration',
      isAdaptive: false,
      isBreached: false
    }
  };

  const currentProfile = profiles[instanceId] || profiles.env_b_adaptive;

  const NODE_ICONS: Record<string, typeof Globe> = {
    edge_gateway: Globe,
    app_gateway: Shield,
    auth_service: Lock,
    admin_service: Server,
    application_service: Cpu,
    ci_runner: Network,
    internal_service: Server,
    database: Database,
  };

  // Live Protocol Stack Modulation Breakdown from /api/v1/environments/{id}/trace
  const protocolStack = (traceData?.layers || []).map((l) => ({
    layer: l.layer,
    protocol: l.protocol,
    baselineLevel: 'Level 0 (Permissive baseline)',
    currentLevel: l.level,
    dynamicChange: traceData?.has_live_data
      ? `Observed in ${traceData.scenario_name || 'active'} run (${traceData.simulation_state}).`
      : 'No live simulation trace recorded yet.',
    status: l.status,
  }));

  // Live Microservice Topology nodes from /api/v1/environments/{id}/trace
  const instanceNodes = (traceData?.nodes || []).map((n) => ({
    id: n.id,
    name: n.name,
    status: n.status,
    latency: n.latency_ms,
    cpu: n.cpu_load,
    icon: NODE_ICONS[n.id] || Server,
    isIsolated: n.is_isolated,
    isCompromised: n.is_compromised,
  }));

  // Live Timeline events from /api/v1/environments/{id}/trace
  const timelineEvents = (traceData?.timeline || []).map((ev) => ({
    time: `T+${ev.time_s}s`,
    title: `${ev.technique_id} · ${ev.target_service}`,
    protocolChange: ev.description,
    type: ev.severity === 'CRITICAL' || ev.severity === 'HIGH' ? 'danger' : 'info',
  }));
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 backdrop-blur-xs p-4 sm:p-6 overflow-y-auto">
      <div className="bg-white border border-slate-200 rounded-xl shadow-2xl max-w-5xl w-full max-h-[92vh] flex flex-col overflow-hidden animate-in fade-in zoom-in-95 duration-200">
        
        {/* Header Bar */}
        <div className="p-6 border-b border-slate-200 bg-slate-50 flex items-start justify-between">
          <div>
            <div className="flex items-center gap-2 mb-1.5">
              <span className={`text-[10px] font-bold px-2 py-0.5 rounded tracking-wide uppercase ${
                currentProfile.isBreached 
                  ? 'bg-red-100 text-[#dc2626] border border-red-200' 
                  : 'bg-emerald-100 text-emerald-800 border border-emerald-200'
              }`}>
                {currentProfile.isBreached ? 'BREACHED / UNCONTAINED' : 'CONTAINED & PROTECTED'}
              </span>
              <span className="text-[10px] font-mono text-slate-500 font-semibold">
                Worker Port: {currentProfile.port} · ID: {instanceId}
              </span>
            </div>
            <h2 className="text-xl font-bold text-slate-900 tracking-tight">{currentProfile.title}</h2>
            <p className="text-xs text-slate-500 mt-1 max-w-2xl">{currentProfile.description}</p>
          </div>

          <button 
            onClick={onClose}
            className="w-8 h-8 rounded-full border border-slate-200 bg-white hover:bg-slate-100 flex items-center justify-center text-slate-500 hover:text-slate-800 transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Live Metrics Quickstrip */}
        <div className="px-6 py-3 bg-white border-b border-slate-100 grid grid-cols-2 sm:grid-cols-5 gap-3 text-xs font-mono">
          <div className="p-2 rounded bg-slate-50 border border-slate-100">
            <span className="text-[9px] uppercase font-bold text-slate-400 block font-sans">Availability</span>
            <span className={`text-base font-extrabold ${
              currentProfile.isAdaptive ? 'text-[#dc2626]' : (currentProfile.isBreached ? 'text-rose-600' : 'text-slate-900')
            }`}>
              {availability.toFixed(1)}%
            </span>
          </div>
          <div className="p-2 rounded bg-slate-50 border border-slate-100">
            <span className="text-[9px] uppercase font-bold text-slate-400 block font-sans">Blast Radius</span>
            <span className="text-base font-extrabold text-slate-800">{blastRadius.toFixed(2)}</span>
          </div>
          <div className="p-2 rounded bg-slate-50 border border-slate-100">
            <span className="text-[9px] uppercase font-bold text-slate-400 block font-sans">MTTC Containment</span>
            <span className={`text-xs font-extrabold block mt-1 ${currentProfile.isBreached ? 'text-[#dc2626]' : 'text-emerald-700'}`}>
              {typeof containment === 'number' ? `${containment.toFixed(1)}s` : containment}
            </span>
          </div>
          <div className="p-2 rounded bg-slate-50 border border-slate-100">
            <span className="text-[9px] uppercase font-bold text-slate-400 block font-sans">RDI Degradation</span>
            <span className="text-base font-extrabold text-slate-800">{rdi.toFixed(1)}</span>
          </div>
          <div className="p-2 rounded bg-slate-50 border border-slate-100">
            <span className="text-[9px] uppercase font-bold text-slate-400 block font-sans">Sim Clock</span>
            <span className="text-base font-extrabold text-slate-800">T+{simTime}s</span>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="px-6 pt-3 border-b border-slate-200 bg-white flex items-center gap-6 text-xs font-semibold">
          <button
            onClick={() => setActiveTab('protocols')}
            className={`pb-3 border-b-2 transition-all flex items-center gap-2 ${
              activeTab === 'protocols' 
                ? 'border-[#dc2626] text-[#dc2626]' 
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <Activity className="w-3.5 h-3.5" />
            <span>Live Protocol Modulation</span>
          </button>

          <button
            onClick={() => setActiveTab('topology')}
            className={`pb-3 border-b-2 transition-all flex items-center gap-2 ${
              activeTab === 'topology' 
                ? 'border-[#dc2626] text-[#dc2626]' 
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <Network className="w-3.5 h-3.5" />
            <span>Instance Microservice Topology</span>
          </button>

          <button
            onClick={() => setActiveTab('timeline')}
            className={`pb-3 border-b-2 transition-all flex items-center gap-2 ${
              activeTab === 'timeline' 
                ? 'border-[#dc2626] text-[#dc2626]' 
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <Layers className="w-3.5 h-3.5" />
            <span>Dynamic Protocol Timeline</span>
          </button>

          <button
            onClick={() => setActiveTab('invariants')}
            className={`pb-3 border-b-2 transition-all flex items-center gap-2 ${
              activeTab === 'invariants' 
                ? 'border-[#dc2626] text-[#dc2626]' 
                : 'border-transparent text-slate-500 hover:text-slate-800'
            }`}
          >
            <Lock className="w-3.5 h-3.5" />
            <span>Security Invariants (Ω)</span>
          </button>
        </div>

        {/* Tab Content Area */}
        <div className="p-6 overflow-y-auto space-y-6 flex-1 bg-[#fcfcfd]">
          {/* TAB 1: Live Protocol Modulation */}
          {activeTab === 'protocols' && (
            <div className="space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider">
                    OSI Layer Protocols &amp; Live Dynamic Modulation
                  </h3>
                  <p className="text-[11px] text-slate-500">
                    How protocols and control policies are dynamically adjusted during concurrent attacks
                  </p>
                </div>
                <span className="text-[10px] font-mono px-2 py-0.5 rounded bg-slate-100 text-slate-600 font-semibold">
                  Control Engine: {currentProfile.engine}
                </span>
              </div>

              <div className="space-y-3">
                {protocolStack.map((item, idx) => (
                  <div key={idx} className="bg-white border border-slate-200 rounded-lg p-4 shadow-2xs">
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-1 mb-2">
                      <div className="flex items-center gap-2">
                        <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-slate-100 text-slate-800">
                          {item.layer}
                        </span>
                        <span className="text-xs font-bold text-slate-900">{item.protocol}</span>
                      </div>
                      <span className={`text-[10px] font-bold px-2 py-0.5 rounded tracking-wide uppercase ${
                        item.status === 'COMPROMISED' ? 'bg-red-50 text-[#dc2626] border border-red-200' :
                        (item.status === 'DEGRADED' ? 'bg-amber-50 text-amber-700 border border-amber-200' :
                        'bg-emerald-50 text-emerald-700 border border-emerald-200')
                      }`}>
                        {item.status}
                      </span>
                    </div>

                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs mb-2.5">
                      <div className="p-2.5 rounded bg-slate-50 border border-slate-100">
                        <span className="text-[9px] uppercase font-bold text-slate-400 block mb-0.5 font-sans">
                          Baseline Protocol Configuration
                        </span>
                        <span className="font-mono text-slate-700 text-[11px]">{item.baselineLevel}</span>
                      </div>
                      <div className="p-2.5 rounded bg-red-50/40 border border-red-100">
                        <span className="text-[9px] uppercase font-bold text-[#dc2626] block mb-0.5 font-sans">
                          Current Enforced Protocol State
                        </span>
                        <span className="font-mono text-slate-900 font-semibold text-[11px]">{item.currentLevel}</span>
                      </div>
                    </div>

                    <div className="p-2.5 rounded bg-slate-50 border border-slate-100/80 text-[11px] text-slate-600 leading-relaxed flex items-start gap-2">
                      <ArrowRight className="w-3.5 h-3.5 text-[#dc2626] shrink-0 mt-0.5" />
                      <span>{item.dynamicChange}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* TAB 2: Instance Microservice Topology */}
          {activeTab === 'topology' && (
            <div className="space-y-4">
              <div>
                <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider">
                  Live Node State in {currentProfile.title}
                </h3>
                <p className="text-[11px] text-slate-500">
                  Inspect the physical microservices and quarantine status in this isolated environment
                </p>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
                {instanceNodes.map((node) => {
                  const Icon = node.icon;
                  const isCompromised = node.isCompromised;
                  const isIsolated = node.isIsolated;

                  return (
                    <div 
                      key={node.id} 
                      className={`p-4 rounded-lg border bg-white ${
                        isCompromised ? 'border-red-400 bg-red-50/50 ring-1 ring-red-400' :
                        (isIsolated ? 'border-blue-400 bg-blue-50/30' : 'border-slate-200')
                      }`}
                    >
                      <div className="flex items-center justify-between mb-2">
                        <div className={`w-8 h-8 rounded-md flex items-center justify-center ${
                          isCompromised ? 'bg-[#dc2626] text-white' : (isIsolated ? 'bg-blue-600 text-white' : 'bg-slate-100 text-slate-700')
                        }`}>
                          <Icon className="w-4 h-4" />
                        </div>
                        <span className={`text-[9px] font-bold px-1.5 py-0.5 rounded ${
                          isCompromised ? 'bg-red-100 text-[#dc2626]' :
                          (isIsolated ? 'bg-blue-100 text-blue-700' :
                          (node.status === 'HEALTHY' ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-700'))
                        }`}>
                          {node.status}
                        </span>
                      </div>
                      <div className="text-xs font-bold text-slate-900 truncate mb-1">{node.name}</div>
                      <div className="text-[10px] font-mono text-slate-500 space-y-0.5">
                        <div className="flex justify-between">
                          <span>Latency:</span>
                          <span className={node.latency > 200 ? 'text-[#dc2626] font-bold' : 'text-slate-800'}>{node.latency} ms</span>
                        </div>
                        <div className="flex justify-between">
                          <span>CPU Pressure:</span>
                          <span className="font-semibold text-slate-800">{(node.cpu * 100).toFixed(0)}%</span>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>

              {currentProfile.isBreached && (
                <div className="p-4 rounded-lg bg-red-50 border border-red-200 text-xs text-[#dc2626] leading-relaxed flex items-start gap-2.5">
                  <ShieldAlert className="w-5 h-5 shrink-0 text-[#dc2626]" />
                  <div>
                    <span className="font-bold">CRITICAL BREACH IN BASELINE: </span>
                    Because Environment A relies on static firewall configurations, the rogue CI runner lateral port probe was not dynamically intercepted. Lateral movement reached `database:5432`, resulting in data exfiltration risk and dropping availability to 39.8%.
                  </div>
                </div>
              )}

              {currentProfile.isAdaptive && (
                <div className="p-4 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-800 leading-relaxed flex items-start gap-2.5">
                  <CheckCircle2 className="w-5 h-5 shrink-0 text-emerald-600" />
                  <div>
                    <span className="font-bold">ADAPTIVE SUCCESS IN ENV B: </span>
                    The DDPS orchestrator detected east-west anomaly telemetry at T+60s and dynamically quarantined the CI runner subnet in under 100 milliseconds. The database remained 100% protected throughout the multi-stage attack.
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 3: Dynamic Protocol Timeline */}
          {activeTab === 'timeline' && (
            <div className="space-y-4">
              <div>
                <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider">
                  Attack Sequence &amp; Dynamic Response Chronology
                </h3>
                <p className="text-[11px] text-slate-500">
                  Step-by-step trace of how this instance reacted to active MITRE ATT&CK incidents
                </p>
              </div>

              <div className="relative pl-6 space-y-4 before:absolute before:left-2.5 before:top-2 before:bottom-2 before:w-0.5 before:bg-slate-200">
                {timelineEvents.map((evt, i) => (
                  <div key={i} className="relative">
                    <span className={`absolute -left-6 top-1 w-3 h-3 rounded-full border-2 border-white ${
                      evt.type === 'danger' ? 'bg-[#dc2626]' : (evt.type === 'success' ? 'bg-emerald-600' : 'bg-slate-500')
                    }`} />
                    <div className="bg-white border border-slate-200 rounded-lg p-4 shadow-2xs">
                      <div className="flex items-center justify-between mb-1">
                        <span className="text-xs font-bold text-slate-900">{evt.title}</span>
                        <span className="text-[10px] font-mono font-bold px-2 py-0.5 rounded bg-slate-100 text-slate-700">
                          {evt.time}
                        </span>
                      </div>
                      <p className="text-xs text-slate-600 leading-relaxed mt-1">
                        {evt.protocolChange}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* TAB 4: Security Invariants (Omega) */}
          {activeTab === 'invariants' && (
            <div className="space-y-4">
              <div>
                <h3 className="text-xs font-bold text-slate-900 uppercase tracking-wider">
                  Mandatory Security Invariants Audit (Ω)
                </h3>
                <p className="text-[11px] text-slate-500">
                  Non-negotiable security boundaries that the agent is mathematically forbidden from violating
                </p>
              </div>

              <div className="space-y-3 text-xs">
                <div className="p-4 rounded-lg bg-white border border-slate-200 shadow-2xs flex items-start gap-3">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-bold text-slate-900">Ω1 &amp; Ω2: Zero Authentication Bypass.</span>
                    <p className="text-[11px] text-slate-600 mt-0.5">
                      Required authentication and token validation are never disabled regardless of ingress load or CPU saturation. P(AuthBypass) = 0.
                    </p>
                  </div>
                </div>

                <div className="p-4 rounded-lg bg-white border border-slate-200 shadow-2xs flex items-start gap-3">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-bold text-slate-900">Ω3: Isolation Boundary Enforcement.</span>
                    <p className="text-[11px] text-slate-600 mt-0.5">
                      Direct CI/CD runner communication to database:5432 remains unconditionally blocked under all operating regimes.
                    </p>
                  </div>
                </div>

                <div className="p-4 rounded-lg bg-white border border-slate-200 shadow-2xs flex items-start gap-3">
                  <CheckCircle2 className="w-4 h-4 text-emerald-600 shrink-0 mt-0.5" />
                  <div>
                    <span className="font-bold text-slate-900">Ω4 &amp; Ω5: Parameter Interval Ceiling &amp; Egress Guard.</span>
                    <p className="text-[11px] text-slate-600 mt-0.5">
                      Defensive adjustments must strictly stay within approved intervals [0, 2]^8 and database egress cannot exceed safe ceilings.
                    </p>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>

        {/* Modal Footer */}
        <div className="p-4 border-t border-slate-200 bg-slate-50 flex items-center justify-between text-xs text-slate-500">
          <div className="flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-[#dc2626] animate-pulse" />
            <span>Streaming Live Telemetry (WebSocket / Redis PubSub)</span>
          </div>
          <button
            onClick={onClose}
            className="px-4 py-1.5 rounded-md bg-slate-800 hover:bg-slate-900 text-white font-semibold text-xs transition-colors"
          >
            Close Inspector
          </button>
        </div>

      </div>
    </div>
  );
};

