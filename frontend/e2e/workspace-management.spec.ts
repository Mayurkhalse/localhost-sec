import { execFileSync } from 'child_process';
import path from 'path';
import { fileURLToPath } from 'url';
import { test, expect } from '@playwright/test';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const repoRoot = path.resolve(__dirname, '../..');
const pythonBin = process.env.CI
  ? 'python'
  : path.resolve(repoRoot, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python');

test.describe('Sprint 09.1 Enterprise Workspace & Organization Switching E2E', () => {
  test('user switches authorized organizations, refreshes tenant data, opens Workspace Settings, and sees RBAC restrictions', async ({
    page,
    request,
  }) => {
    const suffix = Date.now().toString(36).slice(-6);
    const orgA = `e2e-ws-a-${suffix}`;
    const orgB = `e2e-ws-b-${suffix}`;
    const adminUser = `e2e_ws_adm_${suffix}`;
    const multiUser = `e2e_ws_usr_${suffix}`;
    const pass = 'WorkspacePass!2026';

    // Seed an isolated ADMIN user in the active database (works in fresh CI & local DB)
    execFileSync(
      pythonBin,
      [
        '-c',
        `from backend.db.postgres import SessionLocal; from backend.app.auth.security import ensure_user_with_role; db = SessionLocal(); ensure_user_with_role(db, '${adminUser}', '${adminUser}@bastionx.local', '${pass}', 'ADMIN'); db.close()`,
      ],
      { cwd: repoRoot }
    );

    // Login as seeded ADMIN to provision independent test organizations
    const admLogin = await request.post('/api/v1/auth/login', {
      data: { username: adminUser, password: pass },
    });
    expect(admLogin.ok()).toBeTruthy();
    const admToken = (await admLogin.json()).access_token as string;
    const admHeaders = { Authorization: `Bearer ${admToken}` };

    const regMulti = await request.post('/api/v1/auth/register', {
      data: { username: multiUser, email: `${multiUser}@bastionx.local`, password: pass, role: 'VIEWER' },
    });
    expect(regMulti.status()).toBe(201);

    for (const [slug, name] of [
      [orgA, `Alpha Org ${suffix}`],
      [orgB, `Beta Org ${suffix}`],
    ]) {
      const cOrg = await request.post('/api/v1/enterprise/orgs', {
        headers: admHeaders,
        data: { slug, name },
      });
      expect(cOrg.ok()).toBeTruthy();
    }

    // Multi-org user: ANALYST in orgA, VIEWER in orgB
    const mA = await request.post(`/api/v1/enterprise/orgs/${orgA}/members`, {
      headers: admHeaders,
      data: { username: multiUser, role_name: 'ANALYST' },
    });
    expect(mA.ok()).toBeTruthy();
    const mB = await request.post(`/api/v1/enterprise/orgs/${orgB}/members`, {
      headers: admHeaders,
      data: { username: multiUser, role_name: 'VIEWER' },
    });
    expect(mB.ok()).toBeTruthy();

    // Seed an investigation strictly scoped to orgA
    const multiLogin = await request.post('/api/v1/auth/login', {
      data: { username: multiUser, password: pass },
    });
    expect(multiLogin.ok()).toBeTruthy();
    const multiTok = (await multiLogin.json()).access_token as string;
    const invA = await request.post('/api/v1/investigations', {
      headers: { Authorization: `Bearer ${multiTok}`, 'X-Organization-ID': orgA },
      data: { title: `Alpha Only Inv ${suffix}`, target_entity: 'app_api', include_ai: false },
    });
    expect(invA.ok()).toBeTruthy();

    // 1. Login through the real UI
    await page.goto('/');
    await page.getByRole('button', { name: 'Cyber-range', exact: true }).click();
    await page.getByPlaceholder('Username').fill(multiUser);
    await page.getByPlaceholder('Password').fill(pass);
    await page.getByRole('button', { name: 'Sign in' }).click();
    await expect(page.getByText(multiUser).first()).toBeVisible({ timeout: 10_000 });

    // 2. Open Workspace Selector & verify both organizations appear
    const selectorBtn = page.getByTestId('workspace-selector-button');
    await selectorBtn.click();
    const dropdown = page.getByTestId('workspace-dropdown');
    await expect(dropdown).toBeVisible();
    await expect(page.getByTestId(`workspace-option-${orgA}`)).toBeVisible();
    await expect(page.getByTestId(`workspace-option-${orgB}`)).toBeVisible();

    // 3. Switch to orgA and confirm orgA investigation appears
    await page.getByTestId(`workspace-option-${orgA}`).click();
    await expect(selectorBtn).toContainText(`Alpha Org ${suffix}`);
    await page.getByRole('button', { name: 'Investigations', exact: true }).click();
    await expect(page.getByText(`Alpha Only Inv ${suffix}`)).toBeVisible({ timeout: 10_000 });

    // 4. Switch to orgB (VIEWER) and verify orgA investigation disappears (no stale data)
    await selectorBtn.click();
    await expect(dropdown).toBeVisible();
    await page.getByTestId(`workspace-option-${orgB}`).click();
    await expect(selectorBtn).toContainText(`Beta Org ${suffix}`);
    await expect(page.getByText(`Alpha Only Inv ${suffix}`)).toHaveCount(0);

    // 5. Verify VIEWER forbidden state in orgB
    await expect(page.getByText(/requires ANALYST or higher/i)).toBeVisible({ timeout: 10_000 });

    // 6. Open Workspace Settings modal and verify role-aware controls
    await page.getByTestId('workspace-settings-button').click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible();
    await expect(dialog).toContainText(`Beta Org ${suffix}`);
    await expect(dialog).toContainText('VIEWER');
    await expect(dialog).toContainText(/ADMIN only/i);
    await page.getByRole('button', { name: 'Close workspace settings' }).click();
    await expect(dialog).toHaveCount(0);
  });
});
