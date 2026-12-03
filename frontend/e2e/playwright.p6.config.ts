import { defineConfig, devices } from '@playwright/test'

/** P6 Chrome 验收：模拟持仓、风险缺失口径、监测规则和研究提醒。 */
export default defineConfig({
  testDir: './tests',
  testMatch: 'p6-portfolio-monitoring.spec.ts',
  timeout: 30_000,
  reporter: 'list',
  use: {
    baseURL: 'http://127.0.0.1:5173',
    headless: true,
    viewport: { width: 1440, height: 1000 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chrome', use: { ...devices['Desktop Chrome'], channel: 'chrome' } }],
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 5173 --strictPort',
    url: 'http://127.0.0.1:5173',
    reuseExistingServer: true,
    timeout: 60_000,
  },
})
