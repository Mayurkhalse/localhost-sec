import React from 'react';
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { PolicyStackView } from '../components/PolicyStackView';
import * as api from '../services/api';

vi.mock('../services/api', async () => {
  const actual = await vi.importActual<typeof import('../services/api')>('../services/api');
  return {
    ...actual,
    fetchCurrentUser: vi.fn(),
    fetchAegisDetections: vi.fn(),
    fetchAegisIncidents: vi.fn(),
    fetchPendingApprovals: vi.fn(),
    fetchPlatformExecutions: vi.fn(),
    fetchPlatformAudit: vi.fn(),
    fetchMitreCoverage: vi.fn(),
    sendAegisTelemetry: vi.fn(),
  };
});

describe('PolicyStackView Custom Attack Telemetry', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.fetchCurrentUser).mockResolvedValue({
      user_id: 'u-1',
      username: 'analyst_1',
      roles: ['ANALYST'],
      permissions: ['incidents:view', 'defense:propose'],
    });
    vi.mocked(api.fetchAegisDetections).mockResolvedValue([]);
    vi.mocked(api.fetchAegisIncidents).mockResolvedValue([]);
    vi.mocked(api.fetchPendingApprovals).mockResolvedValue([]);
    vi.mocked(api.fetchPlatformExecutions).mockResolvedValue([]);
    vi.mocked(api.fetchPlatformAudit).mockResolvedValue([]);
    vi.mocked(api.fetchMitreCoverage).mockResolvedValue([]);
    vi.mocked(api.sendAegisTelemetry).mockResolvedValue({
      detections: [{ detection_id: 'd-1' }],
      incidents: [{ incident_id: 'i-1' }],
    });
  });

  it('loads attack preset and sends custom telemetry to AEGIS', async () => {
    render(<PolicyStackView />);

    await waitFor(() => {
      expect(screen.getByTestId('custom-telemetry-panel')).toBeInTheDocument();
    });

    fireEvent.change(screen.getByLabelText('Attack Telemetry Preset'), { target: { value: 't1048' } });
    fireEvent.change(screen.getByLabelText('Source ID'), { target: { value: '10.9.9.9' } });
    fireEvent.click(screen.getByTestId('send-custom-telemetry-btn'));

    await waitFor(() => {
      expect(api.sendAegisTelemetry).toHaveBeenCalledWith({
        source_id: '10.9.9.9',
        source_service: 'app_api',
        target_service: 'egress_proxy',
        event_type: 'egress_spike',
        metrics: { egress_mbps: 480 },
      });
      expect(screen.getByText(/Telemetry ingested: 1 detection\(s\), 1 incident\(s\) correlated\./i)).toBeInTheDocument();
    });
  });

  it('paginates incidents and pending approvals with 5/10/50/100 page sizes', async () => {
    vi.mocked(api.fetchAegisIncidents).mockResolvedValue(
      Array.from({ length: 7 }, (_, i) => ({
        incident_id: `inc-${i}`,
        technique_id: `T119${i}`,
        severity: 'high',
        status: 'OPEN',
        summary: `Incident summary ${i}`,
      }))
    );
    vi.mocked(api.fetchPendingApprovals).mockResolvedValue(
      Array.from({ length: 7 }, (_, i) => ({
        approval_id: `aaaa000${i}-1111-2222-3333-444455556666`,
        status: 'PENDING',
        proposed_action: { edge_rate_limit_level: 2 },
      }))
    );

    render(<PolicyStackView />);

    await waitFor(() => {
      expect(screen.getByText('Incidents (7) · Detections (0)')).toBeInTheDocument();
    });

    // Default page size 5 -> Page 1 of 2
    expect(screen.getAllByText('Page 1 of 2')).toHaveLength(2);
    expect(screen.getByText('Incident summary 0')).toBeInTheDocument();
    expect(screen.queryByText('Incident summary 5')).not.toBeInTheDocument();

    // Switch Approvals page size to 10 -> shows all 7, pagination disappears for approvals
    fireEvent.change(screen.getByLabelText('Approvals per page'), { target: { value: '10' } });
    expect(screen.getAllByText('Page 1 of 2')).toHaveLength(1);
    expect(screen.getByText(/aaaa0006/)).toBeInTheDocument();
  });
});
