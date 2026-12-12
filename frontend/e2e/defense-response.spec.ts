import { test, expect } from '@playwright/test';

test.describe('Defense Response, AEGIS & Policy Stack E2E', () => {
  test('navigates to Policy stack view, checks DDPS metadata and AEGIS queue state', async ({ page, request }) => {
    const policyRes = await request.get('/api/v1/policy/metadata');
    expect(policyRes.ok()).toBeTruthy();

    await page.goto('/');
    await page.getByRole('button', { name: /Policy stack/i }).click();
    await expect(page.getByText(/AEGIS Detections, Incidents & Human Approval Queue/i)).toBeVisible();
    await expect(page.getByText(/Sign in on the Cyber-range tab/i)).toBeVisible();
  });
});
