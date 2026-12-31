import { defineConfig } from '@playwright/test'
import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const PORT = 8030
// A fresh, empty Harbour for every run, with the slow local models off.
const dataDir = mkdtempSync(join(tmpdir(), 'recall-e2e-'))

export default defineConfig({
  testDir: 'e2e',
  globalSetup: './e2e/skipWelcome.ts',
  fullyParallel: false,
  workers: 1,
  timeout: 30_000,
  use: {
    baseURL: `http://localhost:${PORT}`,
    trace: 'retain-on-failure',
    // A pretend microphone that beeps, already allowed.
    launchOptions: { args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] },
  },
  webServer: {
    command: `uv --directory ../backend run harbour serve --port ${PORT}`,
    url: `http://localhost:${PORT}/api/settings`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      HARBOUR_DATA_DIR: dataDir,
      HARBOUR_APP_TOKEN: '',
      HARBOUR_PUBLIC_URL: `http://localhost:${PORT}`,
      HARBOUR_AI: 'off',
      HARBOUR_SEMANTIC: 'off',
      HARBOUR_AUTO_TITLES: 'heuristic',
      HARBOUR_TRANSCRIPTION: 'off',
      HARBOUR_LAYOUT: 'off',
    },
  },
})
