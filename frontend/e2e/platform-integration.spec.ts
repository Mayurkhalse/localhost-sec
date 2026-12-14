import { expect, test } from '@playwright/test';

test.describe('Sprint 05.1 Unified Platform Workflow E Operator E2E', () => {
  test('operator signs in, inspects unified overview, simulations, policy/executions/audit, and AI reasoning', async ({
    page,
    request,
  }) => {
    const suffix = Math.random().toString(36).slice(2, 10);
    const username = `pw_s51_${suffix}`;
    const password = 'StrongPassword!123';

    const reg = await request.post('/api/v1/auth/register', {
      data: {
        username,
        email: `${username}@bastionx.local`,
        password,
        role: 'VIEWER',
      },
    });
    expect(reg.status()).toBe(201);

    // Verify health & overview on Overview tab
    await page.goto('/');
    await expect(page.getByText('Platform Status:')).toBeVisible();
    await expect(page.getByText('DB: ok')).toBeVisible();

    // Sign in via Cyber-range tab
    await page.getByRole('button', { name: 'Cyber-range' }).click();
    await page.getByPlaceholder('Username').fill(username);
    await page.getByPlaceholder('Password').fill(password);
    await page.getByRole('button', { name: /Sign in/i }).click();
    await expect(page.getByText(new RegExp(username)).first()).toBeVisible();

    // Return to Overview and verify authenticated PlatformOverview strip
    await page.getByRole('button', { name: 'Overview' }).click();
    await expect(page.getByText('Platform Status:')).toBeVisible();

    // Inspect Simulations tab & real PostgreSQL simulation runs
    await page.getByRole('button', { name: 'Simulations' }).click();
    await expect(page.getByText('Persisted Simulation Runs (PostgreSQL)')).toBeVisible();

    // Inspect Policy Stack, Defense Executions & Approval Audit Explorer
    await page.getByRole('button', { name: 'Policy stack' }).click();
    await expect(page.getByText(/Recent Defense Executions/i)).toBeVisible();
    await expect(page.getByText(/Approval Audit Explorer/i)).toBeVisible();

    // Inspect AI Reasoning tab
    await page.getByRole('button', { name: 'AI reasoning' }).click();
    await expect(page.getByText(/Domain C/i).first()).toBeVisible();
  });
});
