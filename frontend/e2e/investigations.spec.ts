import { expect, test } from '@playwright/test';

test.describe('Sprint 07 Threat Hunting & Investigation Workbench E2E', () => {
  test('viewer signs in, verifies unauthenticated lock, and inspects investigation workbench & attack graph', async ({ page, request }) => {
    const suffix = Math.random().toString(36).slice(2, 10);
    const username = `pw_s7_${suffix}`;
    const password = 'PlaywrightStrongPassword!1';

    const reg = await request.post('/api/v1/auth/register', {
      data: { username, email: `${username}@bastionx.local`, password, role: 'VIEWER' },
    });
    expect(reg.status()).toBe(201);

    await page.goto('/');
    await page.getByRole('button', { name: 'Investigations' }).click();
    await expect(page.getByText(/Sign in on the Cyber-range/i)).toBeVisible();

    await page.getByRole('button', { name: /Cyber-range/i }).click();
    await page.getByPlaceholder('Username').fill(username);
    await page.getByPlaceholder('Password').fill(password);
    await page.getByRole('button', { name: /Sign in/i }).click();
    await expect(page.getByText(new RegExp(username)).first()).toBeVisible();

    await page.getByRole('button', { name: 'Investigations' }).click();
    await expect(page.getByText(/Proactive Threat Hunting/i)).toBeVisible();
    await page.getByRole('button', { name: 'Build Attack Graph' }).click();
    await expect(page.getByText(/nodes/i)).toBeVisible();
  });
});
