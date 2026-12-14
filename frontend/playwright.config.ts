import { defineConfig } from '@playwright/test';
import path from 'path';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const isWin = process.platform === 'win32';
const pythonBin = process.env.CI
  ? 'python'
  : path.resolve(__dirname, isWin ? '../.venv/Scripts/python.exe' : '../.venv/bin/python');

const baseURL = process.env.PLAYWRIGHT_BASE_URL || 'http://127.0.0.1:8000';

export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  retries: 0,
  use: {
    baseURL,
    headless: true,
    trace: 'retain-on-failure',
  },
  webServer: {
    command: `${pythonBin} -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000`,
    cwd: path.resolve(__dirname, '..'),
    url: `${baseURL}/`,
    reuseExistingServer: !process.env.CI,
    timeout: 30_000,
  },
});
