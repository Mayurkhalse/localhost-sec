import { test, expect } from '@playwright/test';

test.describe('Simulation Lifecycle & WebSocket Telemetry E2E', () => {
  test('connects to live WebSocket and observes real backend simulation API lifecycle', async ({ page, request }) => {
    const wsPromise = page.waitForEvent('websocket', (ws) => ws.url().includes('/ws/v1/experiments/'));
    await page.goto('/');
    const ws = await wsPromise;
    expect(ws.url()).toContain('/ws/v1/experiments/exp-live');

    // Verify real backend simulation start -> status -> stop flow
    const startRes = await request.post('/api/simulations/start', {
      data: {
        environment_id: 'ENV-B',
        scenario_id: 'brute_force',
        experiment_mode: 'adaptive',
        ground_truth_technique_id: 'T1110',
      },
    });
    expect(startRes.ok()).toBeTruthy();
    const startJson = await startRes.json();
    expect(startJson.run_id).toBeTruthy();

    const stopRes = await request.post(`/api/simulations/${startJson.run_id}/stop`);
    expect(stopRes.ok()).toBeTruthy();

    await page.getByRole('button', { name: /Simulations/i }).click();
    await expect(page.locator('main')).toBeVisible();
  });
});
