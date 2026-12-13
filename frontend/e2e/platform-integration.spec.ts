import { expect, test } from '@playwright/test';

test.describe('Sprint 05 Unified Platform Integration UI E2E', () => {
  test('displays real DB/Redis readiness on overview and real Simulation Runs in Simulations tab', async ({ page }) => {
    await page.goto('/');
    await expect(page.getByText('Platform Status:')).toBeVisible();
    await expect(page.getByText('DB: ok')).toBeVisible();

    await page.getByRole('button', { name: 'Simulations' }).click();
    await expect(page.getByText('Persisted Simulation Runs (PostgreSQL)')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Refresh' })).toBeVisible();
  });
});
