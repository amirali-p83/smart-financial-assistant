import { defineConfig, devices } from '@playwright/test'

/**
 * Phase-4 E2E (docs/08): the "register cheque → dashboard" scenario must stay
 * green. The backend (with its demo seed) and the frontend preview are expected
 * to be running; `scripts/run_e2e.sh` boots them. Viewports 390/820/1440 mirror
 * the responsive acceptance criteria (NFR-07).
 */
export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: 'list',
  use: {
    baseURL: 'http://localhost:5173',
    trace: 'retain-on-failure',
    locale: 'fa-IR',
    timezone: 'Asia/Tehran',
  },
  projects: [
    { name: 'mobile-390', use: { ...devices['Pixel 5'], viewport: { width: 390, height: 844 } } },
    { name: 'tablet-820', use: { viewport: { width: 820, height: 1180 } } },
    { name: 'desktop-1440', use: { viewport: { width: 1440, height: 900 } } },
  ],
})
