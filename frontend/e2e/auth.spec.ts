import { test, expect } from '@playwright/test';

test.describe('Sign In & Register Page E2E', () => {
  test('user can register a new VIEWER account, sign out, and sign back in via the Auth page', async ({ page }) => {
    const suffix = Date.now().toString(36).slice(-6);
    const uname = `e2e_reg_${suffix}`;
    const email = `${uname}@bastionx.local`;
    const pass = 'RegPass!2026';

    await page.goto('/');

    // Open dedicated Login / Register page from sidebar
    await page.getByRole('button', { name: /Login \/ Register/i }).click();
    const authView = page.getByTestId('auth-view');
    await expect(authView).toBeVisible();

    // Switch to Register tab and create VIEWER account
    await authView.getByRole('tab', { name: 'Register' }).click();
    await authView.getByLabel('Username').fill(uname);
    await authView.getByLabel('Email').fill(email);
    await authView.getByLabel('Password').fill(pass);
    await authView.getByRole('button', { name: 'Create account' }).click();

    // Verify signed-in state in sidebar
    await expect(page.getByText(new RegExp(uname)).first()).toBeVisible({ timeout: 10000 });
    await expect(page.getByRole('button', { name: /^Account$/i })).toBeVisible();

    // Open Account page and Sign out
    await page.getByRole('button', { name: /^Account$/i }).click();
    await expect(page.getByTestId('auth-view-signed-in')).toBeVisible();
    await page.getByTestId('auth-view-signed-in').getByRole('button', { name: /Sign out/i }).click();

    // Sign back in via Sign in tab
    await expect(page.getByTestId('auth-view')).toBeVisible();
    await page.getByTestId('auth-view').getByLabel('Username').fill(uname);
    await page.getByTestId('auth-view').getByLabel('Password').fill(pass);
    await page.getByTestId('auth-view').getByRole('button', { name: 'Sign in' }).click();

    await expect(page.getByText(new RegExp(uname)).first()).toBeVisible({ timeout: 10000 });
  });
});
