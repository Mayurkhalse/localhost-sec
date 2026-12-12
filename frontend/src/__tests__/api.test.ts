import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import {
  fetchTrainingStatus,
  startSimulation,
  stopSimulation,
  fetchExperimentReport,
  subscribeToTelemetry,
} from '../services/api';

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  url: string;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onclose: (() => void) | null = null;
  close = vi.fn(() => {
    if (this.onclose) this.onclose();
  });

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
  }
}

describe('API client & WebSocket telemetry', () => {
  beforeEach(() => {
    MockWebSocket.instances = [];
    vi.stubGlobal('WebSocket', MockWebSocket as unknown as typeof WebSocket);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    vi.useRealTimers();
  });

  it('fetchTrainingStatus returns parsed JSON and throws on HTTP error', async () => {
    const mockFetch = vi.fn().mockResolvedValueOnce({
      ok: true,
      json: async () => ({ experiment_id: 'exp-1', is_running: true }),
    });
    vi.stubGlobal('fetch', mockFetch);

    const status = await fetchTrainingStatus('exp-1');
    expect(status.is_running).toBe(true);
    expect(mockFetch).toHaveBeenCalledWith('/api/v1/training/exp-1/status');

    mockFetch.mockResolvedValueOnce({ ok: false, status: 500 });
    await expect(fetchTrainingStatus('exp-1')).rejects.toThrow('Failed to fetch training status');
  });

  it('startSimulation & stopSimulation post expected payloads', async () => {
    const mockFetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ status: 'started' }),
    });
    vi.stubGlobal('fetch', mockFetch);

    await startSimulation({ experiment_id: 'exp-9', scenario_name: 'black_sky', max_episodes: 2 });
    expect(mockFetch).toHaveBeenCalledWith(
      '/api/v1/training/start',
      expect.objectContaining({ method: 'POST' })
    );

    await stopSimulation('exp-9');
    expect(mockFetch).toHaveBeenCalledWith('/api/v1/training/exp-9/stop', { method: 'POST' });
  });

  it('fetchExperimentReport throws on 404 for unknown experiment', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValueOnce({ ok: false, status: 404 }));
    await expect(fetchExperimentReport('unknown')).rejects.toThrow('Failed to fetch experiment report');
  });

  it('subscribeToTelemetry parses messages, ignores malformed JSON, reconnects on drop, and cleans up', () => {
    vi.useFakeTimers();
    const onMessage = vi.fn();
    const errSpy = vi.spyOn(console, 'error').mockImplementation(() => {});

    const unsubscribe = subscribeToTelemetry('exp-ws', onMessage);
    expect(MockWebSocket.instances).toHaveLength(1);
    const ws1 = MockWebSocket.instances[0];
    expect(ws1.url).toContain('/ws/v1/experiments/exp-ws');

    // Valid JSON message
    ws1.onmessage?.({ data: JSON.stringify({ event_type: 'environment.telemetry', step: 5 }) });
    expect(onMessage).toHaveBeenCalledWith(expect.objectContaining({ step: 5 }));

    // Malformed JSON does not crash
    ws1.onmessage?.({ data: '{bad-json' });
    expect(errSpy).toHaveBeenCalled();

    // Unexpected close triggers reconnect after 2000ms
    ws1.onclose?.();
    vi.advanceTimersByTime(2000);
    expect(MockWebSocket.instances).toHaveLength(2);

    // Explicit unsubscribe closes socket and prevents further reconnects
    unsubscribe();
    vi.advanceTimersByTime(5000);
    expect(MockWebSocket.instances).toHaveLength(2);
  });
});
