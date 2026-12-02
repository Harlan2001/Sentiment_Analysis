import { defineConfig } from '@playwright/test'

const preview = process.env.HOME_E2E_PREVIEW === '1'
const port = preview ? 4173 : 5173

/** Browser-only home checks: all /sapi responses are mocked inside home.spec.ts. */
export default defineConfig({
  testDir: './tests',
  testMatch: 'home.spec.ts',
  timeout: 45_000,
  workers: 1,
  reporter: 'list',
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    headless: true,
    viewport: { width: 1280, height: 800 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  webServer: {
    command: preview
      ? 'npm run preview -- --host 127.0.0.1 --port 4173 --strictPort'
      : 'npm run dev -- --host 127.0.0.1 --port 5173 --strictPort',
    url: `http://127.0.0.1:${port}`,
    reuseExistingServer: true,
    timeout: 60_000,
  },
})
