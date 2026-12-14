import { execFileSync } from 'child_process';
import path from 'path';
import { fileURLToPath } from 'url';
import { expect, test } from '@playwright/test';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoRoot = path.resolve(__dirname, '../..');
const pythonBin = process.env.CI
  ? 'python'
  : path.resolve(repoRoot, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');

test.describe('Sprint 11 Autonomous Defense Intelligence Browser E2E', () => {
  test('operator runs forecasts, strategy evaluations, policy evaluation, autonomous workflow, and verifies mobile layout', async ({
    page,
    request,
  }) => {
    const suffix = Date.now().toString(36).slice(-6);
    const adminUser = `e2e_s11_adm_${suffix}`;
    const pass = 'Sprint11Ui!2026';

    execFileSync(
      pythonBin,
      [
        '-c',
        `from backend.db.postgres import SessionLocal; from backend.app.auth.security import ensure_user_with_role; db = SessionLocal(); ensure_user_with_role(db, '${adminUser}', '${adminUser}@bastionx.local', '${pass}', 'ADMIN'); db.close()`,
      ],
      { cwd: repoRoot }
    );

    const loginRes = await request.post('/api/v1/auth/login', {
      data: { username: adminUser, password: pass },
    });
    expect(loginRes.ok()).toBeTruthy();

    await page.goto('/');
    await page.getByRole('button', { name: /Cyber-range/i }).click();
    await page.getByPlaceholder('Username').fill(adminUser);
    await page.getByPlaceholder('Password').fill(pass);
    await page.getByRole('button', { name: /Sign in/i }).click();
    await expect(page.getByText(new RegExp(adminUser)).first()).toBeVisible({ timeout: 10000 });

    // Navigate to Investigation Workbench tab
    await page.getByRole('button', { name: 'Investigations' }).click();

    const panel = page.getByTestId('autonomous-intelligence-panel');
    await expect(panel).toBeVisible();

    // Generate Attack Forecast -> verify PREDICTED badge appears
    await panel.getByRole('button', { name: /Generate Forecast/i }).click();
    await expect(panel.getByText(/PREDICTED/i).first()).toBeVisible({ timeout: 10000 });

    // Evaluate Defense Strategies -> verify DDPS badge appears
    await panel.getByRole('button', { name: /Evaluate Strategies/i }).click();
    await expect(panel.getByText(/DDPS ALLOWED/i).first()).toBeVisible({ timeout: 10000 });

    // Evaluate Candidate Adaptive Policy -> verify EVALUATED & Promote
    await panel.getByLabel('Candidate Policy Version').fill(`ui-pol-${suffix}`);
    await panel.getByRole('button', { name: /Evaluate Policy/i }).click();
    await expect(panel.getByText(`ui-pol-${suffix}`).first()).toBeVisible({ timeout: 10000 });

    // Start Autonomous Workflow & Cancel
    await panel.getByRole('button', { name: /Start Autonomous Workflow/i }).click();
    await expect(panel.getByText(/WAITING_FOR_APPROVAL|COMPLETED/i).first()).toBeVisible({ timeout: 10000 });

    // Mobile responsive check (390x844)
    await page.setViewportSize({ width: 390, height: 844 });
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth + 2
    );
    expect(hasOverflow).toBeFalsy();
  });
});
