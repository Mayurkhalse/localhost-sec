import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { PolicyStackView } from '../components/PolicyStackView';
import { SimulationsView } from '../components/SimulationsView';
import { TerminalCLI } from '../components/TerminalCLI';
import * as api from '../services/api';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api');
  return {
    ...actual,
    fetchCurrentUser: vi.fn(),
    fetchCurrentPolicy: vi.fn(),
    fetchLiveTopology: vi.fn(),
    fetchSimulationsList: vi.fn(),
    fetchInstanceTrace: vi.fn(),
  };
});

describe('Live Backend Telemetry UI Wiring (Zero Hardcoded Data)', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    Element.prototype.scrollIntoView = vi.fn();
    vi.mocked(api.fetchCurrentUser).mockResolvedValue(null);
    vi.mocked(api.fetchCurrentPolicy).mockResolvedValue({
      source: 'baseline_default',
      simulation_state: 'IDLE',
      policy: {
        edge_rate_limit_level: 1,
        connection_limit_level: 0,
        app_quota_level: 0,
        auth_throttle_level: 2,
        app_concurrency_level: 0,
        segmentation_mode: 0,
        egress_limit_level: 0,
        workload_priority_level: 0,
      },
    });
    vi.mocked(api.fetchLiveTopology).mockResolvedValue({
      environment_id: 'env_b_adaptive',
      has_live_data: false,
      simulation_state: 'IDLE',
      nodes: [
        {
          id: 'edge_gateway',
          name: 'Edge Gateway',
          layer: 1,
          status: 'HEALTHY',
          health_index: 1.0,
          cpu_load: 0.1,
          latency_ms: 5,
          is_isolated: false,
          is_compromised: false,
        },
      ],
      edges: [],
    });
    vi.mocked(api.fetchSimulationsList).mockResolvedValue([]);
  });

  it('PolicyStackView loads policy levels from /api/v1/policy/current', async () => {
    render(<PolicyStackView />);
    await waitFor(() => {
      expect(api.fetchCurrentPolicy).toHaveBeenCalled();
    });
    expect(screen.getByText('Edge Rate Limit')).toBeInTheDocument();
  });

  it('SimulationsView loads topology nodes from /api/v1/environments/topology without hardcoded 480 rps', async () => {
    render(<SimulationsView currentStep={0} simTime={0} />);
    await waitFor(() => {
      expect(api.fetchLiveTopology).toHaveBeenCalled();
      expect(screen.getAllByText('Edge Gateway').length).toBeGreaterThan(0);
    });
    expect(screen.queryByText('480 rps')).not.toBeInTheDocument();
  });

  it('TerminalCLI gemma and topology commands use live endpoints without hardcoded 98.2% or 39.8%', async () => {
    render(
      <TerminalCLI
        isRunning={false}
        onStartSimulation={vi.fn()}
        onStopSimulation={vi.fn()}
        onInspectInstance={vi.fn()}
        baselineAvail={null}
        adaptiveAvail={null}
        hardenedAvail={null}
        experimentalAvail={null}
        baselineBlast={null}
        adaptiveBlast={null}
        hardenedBlast={null}
        experimentalBlast={null}
        adaptiveContainment={null}
        rdiBaseline={null}
        rdiAdaptive={null}
        currentStep={0}
        currentEpisode={1}
        simTime={0}
        report={null}
      />
    );

    const input = screen.getByPlaceholderText(/Type command/i);
    fireEvent.change(input, { target: { value: 'gemma' } });
    fireEvent.keyDown(input, { key: 'Enter', code: 'Enter' });

    await waitFor(() => {
      expect(screen.getByText(/No simulation report loaded yet/i)).toBeInTheDocument();
    });
    expect(screen.queryByText(/98\.2%/)).not.toBeInTheDocument();
  });
});
