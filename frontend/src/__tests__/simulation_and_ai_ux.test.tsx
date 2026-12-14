import React from 'react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import App from '../App';
import { BenchmarkTable } from '../components/BenchmarkTable';
import { AiReasoningView } from '../components/AiReasoningView';
import * as api from '../services/api';

describe('Sprint 09.2 Honest Simulation States & AI Reasoning UX', () => {
  beforeEach(() => {
    Element.prototype.scrollIntoView = vi.fn();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('App shows NOT_STARTED empty state and no fabricated 39.8% / 98.2% metrics before a simulation runs', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes('/health/ready')) return new Response(JSON.stringify({ status: 'ok', database: 'ok', redis: 'ok' }), { status: 200 });
        if (url.includes('/experiments/exp-live/report')) {
          return new Response(
            JSON.stringify({ experiment_id: 'exp-live', status: 'NOT_STARTED', benchmark_summary: null }),
            { status: 200 }
          );
        }
        if (url.includes('/training/exp-live/status')) {
          return new Response(JSON.stringify({ experiment_id: 'exp-live', is_running: false }), { status: 200 });
        }
        return new Response(JSON.stringify({}), { status: 200 });
      })
    );
    vi.stubGlobal(
      'WebSocket',
      class {
        close() {}
      }
    );

    render(<App />);
    await waitFor(() => expect(screen.getByTestId('simulation-empty-state')).toBeInTheDocument());
    expect(screen.queryByText('39.8%')).not.toBeInTheDocument();
    expect(screen.queryByText('98.2%')).not.toBeInTheDocument();
    expect(screen.getByTestId('no-benchmark-results')).toBeInTheDocument();
  });

  it('BenchmarkTable distinguishes zero-valued metrics from unavailable null metrics', () => {
    const { rerender } = render(
      <BenchmarkTable
        baselineAvail={null}
        adaptiveAvail={null}
        hardenedAvail={null}
        experimentalAvail={null}
        baselineBlast={null}
        adaptiveBlast={null}
        hardenedBlast={null}
        experimentalBlast={null}
        mttcAdaptive={null}
        rdiAdaptive={null}
        rdiBaseline={null}
        simulationState="NOT_STARTED"
      />
    );
    expect(screen.getByTestId('no-benchmark-results')).toBeInTheDocument();

    rerender(
      <BenchmarkTable
        baselineAvail={0}
        adaptiveAvail={100}
        hardenedAvail={95}
        experimentalAvail={80}
        baselineBlast={0.2}
        adaptiveBlast={0}
        hardenedBlast={0}
        experimentalBlast={0.05}
        mttcAdaptive="0.0s"
        rdiAdaptive={0}
        rdiBaseline={40}
        simulationState="COMPLETED"
        runId="run-zero-test"
      />
    );
    expect(screen.queryByTestId('no-benchmark-results')).not.toBeInTheDocument();
    expect(screen.getByText('0.0%')).toBeInTheDocument();
    expect(screen.getByText('100.0%')).toBeInTheDocument();
  });

  it('AiReasoningView prevents duplicate submissions, labels DETERMINISTIC_FALLBACK, and handles TIMEOUT with Retry', async () => {
    const user = userEvent.setup();
    vi.spyOn(api, 'fetchCurrentUser').mockResolvedValue({
      username: 'op_test',
      permissions: ['defense:propose', 'incidents:view'],
    });
    vi.spyOn(api, 'fetchAIProviderHealth').mockResolvedValue({
      operating_state: 'ONLINE',
      provider: 'gemini',
      model: 'gemma-4-26b-a4b-it',
      detail: 'ok',
    });
    vi.spyOn(api, 'fetchAegisIncidents').mockResolvedValue([
      { incident_id: 'inc-12345678', technique_id: 'T1190', severity: 'HIGH', target_service: 'app_api' },
    ]);
    vi.spyOn(api, 'fetchIncidentAIAnalyses').mockResolvedValue([]);

    let resolveReq!: (v: unknown) => void;
    const reqSpy = vi.spyOn(api, 'requestAIReasoning').mockImplementation(
      () => new Promise((r) => { resolveReq = r; })
    );

    render(<AiReasoningView />);
    const btn = await screen.findByTestId('request-ai-reasoning-btn');
    await user.click(btn);
    expect(screen.getByTestId('ai-reasoning-loading')).toBeInTheDocument();
    await user.click(btn); // duplicate click ignored while busy
    expect(reqSpy).toHaveBeenCalledTimes(1);

    // Resolve with deterministic fallback
    resolveReq({
      reasoning_id: 'r-1',
      incident_id: 'inc-12345678',
      summary: 'Fallback summary',
      validation_status: 'VALIDATED',
      threat_assessment: { severity: 'HIGH', confidence: 0.7, calibrated_confidence: 0.7, reasoning: 'Rule based' },
      attack_analysis: { techniques: ['T1190'], attack_stage: 'initial_access', observed_behaviors: [] },
      evidence: [],
      uncertainties: [],
      additional_data_required: [],
      model_metadata: { provider: 'gemini', model: 'gemma-4-26b-a4b-it', origin: 'DETERMINISTIC_FALLBACK', operating_state: 'DEGRADED' },
    });
    await waitFor(() => expect(screen.getByTestId('ai-execution-classification')).toHaveTextContent('DETERMINISTIC_FALLBACK'));

    // Test TIMEOUT error & Retry button
    reqSpy.mockRejectedValueOnce(new api.AIReasoningRequestError('Timed out', 'TIMEOUT'));
    await user.click(screen.getByTestId('request-ai-reasoning-btn'));
    await waitFor(() => expect(screen.getByTestId('ai-reasoning-error')).toHaveTextContent('TIMEOUT'));
    expect(screen.getByRole('button', { name: /Retry/i })).toBeInTheDocument();
  });
});
