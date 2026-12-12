import { test, expect } from '@playwright/test';

test.describe('Dashboard E2E (Real Backend)', () => {
  test('loads BastionX dashboard and fetches real training status from backend', async ({ page }) => {
    const statusResponsePromise = page.waitForResponse(
      (res) => res.url().includes('/api/v1/training/exp-live/status') && res.status() === 200
    );

    await page.goto('/');
    await statusResponsePromise;

    await expect(page.getByText('BASTION X', { exact: true })).toBeVisible();
    await expect(page.getByRole('button', { name: /Overview/i })).toBeVisible();
  });

  test('handles backend 500 error gracefully without crashing UI', async ({ page }) => {
    await page.route('**/api/v1/experiments/*/report', (route) =>
      route.fulfill({ status: 500, body: JSON.stringify({ detail: 'Simulated backend error' }) })
    );

    await page.goto('/');
    await expect(page.getByText('BASTION X', { exact: true })).toBeVisible();
  });
});
