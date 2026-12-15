import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, act } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Header } from '../components/Header';
import { MetricsCards } from '../components/MetricsCards';
import { BenchmarkTable } from '../components/BenchmarkTable';
import App from '../App';

describe('Dashboard & Lifecycle Components', () => {
  beforeEach(() => {
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('renders Header idle vs running training indicators and triggers callbacks', async () => {
    const user = userEvent.setup();
    const onRun = vi.fn();
    const onStop = vi.fn();
    const onSelectEnv = vi.fn();

    const { rerender } = render(
      <Header
        isRunning={false}
        onRunSimulation={onRun}
        onStopSimulation={onStop}
        selectedScenario="black_sky"
        onSelectScenario={vi.fn()}
        selectedEnvironment="all"
        onSelectEnvironment={onSelectEnv}
      />
    );

    const runBtn = screen.getByRole('button', { name: /run simulation/i });
    await user.click(runBtn);
    expect(onRun).toHaveBeenCalledTimes(1);

    const policyFocusSelect = screen.getByLabelText(/policy focus/i);
    await user.selectOptions(policyFocusSelect, 'env_c_hardened');
    expect(onSelectEnv).toHaveBeenCalledWith('env_c_hardened');

    const onNavHome = vi.fn();
    rerender(
      <Header
        isRunning={false}
        onRunSimulation={onRun}
        onStopSimulation={onStop}
        selectedScenario="black_sky"
        onSelectScenario={vi.fn()}
        currentTab="policy-stack"
        workspaceLabel="acme-soc"
        onNavigateHome={onNavHome}
      />
    );
    expect(screen.queryByText('Defence overview')).not.toBeInTheDocument();
    expect(screen.getByText('Policy stack')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'acme-soc' }));
    expect(onNavHome).toHaveBeenCalledTimes(1);

    rerender(
      <Header
        isRunning={true}
        onRunSimulation={onRun}
        onStopSimulation={onStop}
        selectedScenario="black_sky"
        onSelectScenario={vi.fn()}
        episode={2}
        step={14}
      />
    );

    expect(screen.getByText(/Ep 2 · T\+14s/)).toBeInTheDocument();
    const stopBtn = screen.getByRole('button', { name: /stop simulation/i });
    await user.click(stopBtn);
    expect(onStop).toHaveBeenCalledTimes(1);
  });

  it('renders MetricsCards and BenchmarkTable with real and zero/empty states', () => {
    render(
      <>
        <MetricsCards
          adaptiveAvailability={0}
          baselineAvailability={0}
          containmentTime="N/A"
          adaptiveBlastRadius={0}
          baselineBlastRadius={0}
        />
        <BenchmarkTable
          baselineAvail={45.0}
          adaptiveAvail={94.2}
          hardenedAvail={96.0}
          experimentalAvail={80.1}
          baselineBlast={0.25}
          adaptiveBlast={0.0}
          hardenedBlast={0.0}
          experimentalBlast={0.0}
          mttcAdaptive="2.0s"
          rdiAdaptive={5.8}
          rdiBaseline={55.0}
        />
      </>
    );

    expect(screen.getByText('N/A')).toBeInTheDocument();
    expect(screen.getByText('94.2%')).toBeInTheDocument();
    expect(screen.getByText('45.0%')).toBeInTheDocument();
  });

  it('App handles offline/404 report gracefully and updates live metrics from WebSocket', async () => {
    class FakeWS {
      static latest: FakeWS | null = null;
      onmessage: ((ev: { data: string }) => void) | null = null;
      onerror: ((ev: Event) => void) | null = null;
      onclose: (() => void) | null = null;
      close = vi.fn();
      constructor() {
        FakeWS.latest = this;
      }
    }
    vi.stubGlobal('WebSocket', FakeWS as unknown as typeof WebSocket);
    vi.spyOn(console, 'warn').mockImplementation(() => {});

    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 404,
        json: async () => ({ detail: 'Not found' }),
      })
    );

    render(<App />);
    await waitFor(() => {
      expect(FakeWS.latest).not.toBeNull();
    });

    await act(async () => {
      FakeWS.latest?.onmessage?.({
        data: JSON.stringify({
          event_type: 'environment.telemetry',
          experiment_id: 'exp-live',
          episode: 1,
          step: 12,
          timestamp: Date.now(),
          workers: {
            env_a_baseline: {
              reward: 0.1,
              metrics: { effective_availability_pct: 51.2, blast_radius_factor: 0.25, resilience_degradation_index: 40.0 },
              enforced_policy: {},
            },
            env_b_adaptive: {
              reward: 0.8,
              metrics: { effective_availability_pct: 95.4, blast_radius_factor: 0.0, mean_time_to_containment_s: 3.0, resilience_degradation_index: 4.6 },
              enforced_policy: { edge_rate_limit_level: 2, connection_limit_level: 1, app_quota_level: 1, auth_throttle_level: 2, app_concurrency_level: 1, segmentation_mode: 2, egress_limit_level: 1, workload_priority_level: 2 },
            },
            env_c_hardened: {
              reward: 0.7,
              metrics: { effective_availability_pct: 96.0, blast_radius_factor: 0.0, resilience_degradation_index: 4.0 },
              enforced_policy: {},
            },
            env_d_experimental: {
              reward: 0.5,
              metrics: { effective_availability_pct: 81.3, blast_radius_factor: 0.0, resilience_degradation_index: 18.7 },
              enforced_policy: {},
            },
          },
        }),
      });
    });

    expect(screen.getAllByText('95.4%').length).toBeGreaterThan(0);
    expect(screen.getAllByText('3.0s').length).toBeGreaterThan(0);
  });
});
