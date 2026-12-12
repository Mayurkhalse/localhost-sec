import { test, expect } from '@playwright/test';

test.describe('Domain C AI Security Reasoning UI E2E', () => {
  test('navigates to AI reasoning tab and verifies auth/provider status gate', async ({ page }) => {
    await page.goto('/');
    await page.getByRole('button', { name: /AI reasoning/i }).click();
    await expect(page.getByText(/Domain C: AI Security Reasoning Engine/i)).toBeVisible();
    await expect(page.getByText(/Sign in on the/i)).toBeVisible();
  });
});
