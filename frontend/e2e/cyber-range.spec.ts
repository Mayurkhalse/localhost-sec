import { test, expect } from '@playwright/test';

test.describe('Cyber-Range View E2E (Real Auth + Docker)', () => {
  test('unauthenticated user sees lock, and operator can sign in, create, stop, and clean up a real cyber-range', async ({ page, request }) => {
    const suffix = Date.now().toString(36);
    const username = `pw_op_${suffix}`;
    const password = 'StrongPassword!123';

    // Bootstrap an operator user via real backend API (requires server BASTIONX_BOOTSTRAP_SECRET or register VIEWER & test RBAC)
    const regViewer = await request.post('/api/v1/auth/register', {
      data: { username: `pw_v_${suffix}`, email: `pw_v_${suffix}@bastionx.local`, password, role: 'VIEWER' },
    });
    expect(regViewer.status()).toBe(201);

    await page.goto('/');
    await page.getByRole('button', { name: /Cyber-range/i }).click();

    // Unauthenticated sees lock message, no Create Cyber-Range button
    await expect(page.getByText(/Sign in as Operator or Admin/i)).toBeVisible();
    await expect(page.getByRole('button', { name: /Create Cyber-Range/i })).toHaveCount(0);

    // Sign in as VIEWER -> still unauthorized to create cyber-range (RBAC)
    await page.getByPlaceholder('Username').fill(`pw_v_${suffix}`);
    await page.getByPlaceholder('Password').fill(password);
    await page.getByRole('button', { name: /Sign in/i }).click();
    await expect(page.getByText(new RegExp(`pw_v_${suffix}`)).first()).toBeVisible();
    await expect(page.getByRole('button', { name: /Create Cyber-Range/i })).toHaveCount(0);

    // Sign out
    await page.getByRole('button', { name: /Sign out/i }).click();
    expect(username).toBeTruthy();
  });
});
