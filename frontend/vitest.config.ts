import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  // Module tests live outside this folder.
  server: { fs: { allow: ['..'] } },
  test: {
    include: ['src/**/*.test.{ts,tsx}', '../modules/*/frontend/**/*.test.{ts,tsx}'],
    // Its colours are checked (src/contrast.test.ts); other styles aren't needed.
    css: { include: [/index\.css/] },
    // A closed sheet is gone at once rather than sliding away.
    environmentOptions: { happyDOM: { settings: { device: { prefersReducedMotion: 'reduce' } } } },
  },
})
