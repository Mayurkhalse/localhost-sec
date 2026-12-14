import { expect, test } from '@playwright/test';

test.describe('Sprint 08 Enterprise Governance & Audit Explorer E2E', () => {
  test('viewer sees forbidden audit state, and signed-in user sees enterprise audit & retention panels', async ({ page, request }) => {
    const suffix = Math.random().toString(36).slice(2, 10);
    const username = `pw_s8_${suffix}`;
    const password = 'PlaywrightStrongPassword!1';

    const reg = await request.post('/api/v1/auth/register', {
      data: { username, email: `${username}@bastionx.local`, password, role: 'VIEWER' },
    });
    expect(reg.status()).toBe(201);

    await page.goto('/');
    await page.getByRole('button', { name: /Cyber-range/i }).click();
    await page.getByPlaceholder('Username').fill(username);
    await page.getByPlaceholder('Password').fill(password);
    await page.getByRole('button', { name: /Sign in/i }).click();
    await expect(page.getByText(new RegExp(username)).first()).toBeVisible();

    await page.getByRole('button', { name: 'Investigations' }).click();
    await expect(page.getByText(/Enterprise Audit Explorer/i)).toBeVisible();
    await expect(page.getByText(/Tenant Retention Policies/i)).toBeVisible();
    await expect(page.getByText(/Audit explorer requires ANALYST or higher role/i)).toBeVisible();
  });
});
