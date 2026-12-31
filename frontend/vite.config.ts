import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

/** Writes dist/sw.js, which keeps the app on the device: the page, everything it loads at once, and the main font. */
function serviceWorker(): Plugin {
  const at = (path: string) => fileURLToPath(new URL(path, import.meta.url))
  return {
    name: 'service-worker',
    apply: 'build',
    closeBundle() {
      const page = readFileSync(at('dist/index.html'), 'utf8')
      const loaded = [...page.matchAll(/(?:src|href)="(\/[^"]+\.(?:js|css|svg))"/g)].map((m) => m[1])
      const font = readdirSync(at('dist/assets')).filter((f) => /^inter-latin-wght-normal.*\.woff2$/.test(f))
      const files = [...new Set([...loaded, ...font.map((f) => `/assets/${f}`)])]
      const worker = readFileSync(at('src/offline/sw.js'), 'utf8').replace('__FILES__', () => JSON.stringify(files))
      const build = createHash('sha256').update(page).update(worker).digest('hex').slice(0, 12)
      writeFileSync(at('dist/sw.js'), worker.replaceAll('__BUILD__', build))
      // The page says which build it is, so it can tell when the worker has a newer one.
      writeFileSync(at('dist/index.html'), page.replace('</head>', `  <meta name="build" content="${build}" />\n  </head>`))
    },
  }
}

/** Puts opening.js at the top of the page, before anything is painted. It's a file because the server refuses inline
 * scripts, and named by what's in it so that a new one is never mistaken for the one kept on the device. */
function opening(): Plugin {
  const code = () => readFileSync(fileURLToPath(new URL('src/offline/opening.js', import.meta.url)), 'utf8')
  const fileName = () => `assets/opening-${createHash('sha256').update(code()).digest('hex').slice(0, 8)}.js`
  return {
    name: 'opening',
    generateBundle() {
      this.emitFile({ type: 'asset', fileName: fileName(), source: code() })
    },
    transformIndexHtml(_html, { server }) {
      if (server) return [{ tag: 'script', children: code(), injectTo: 'head-prepend' }]
      return [{ tag: 'script', attrs: { src: `/${fileName()}` }, injectTo: 'head-prepend' }]
    },
  }
}

export default defineConfig({
  plugins: [react(), tailwindcss(), opening(), serviceWorker()],
  // Modules in ../modules reach the app's own code as '@/…'.
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  build: {
    rolldownOptions: {
      output: {
        // Libraries go in chunks of their own, which keep their names (and the browser's cached copy) until a
        // library changes. An update to Harbour's own code then downloads a fraction of the app, not all of it.
        // These are all loaded with the page, not lazily, so a rebuild never leaves an open app missing a chunk.
        codeSplitting: {
          groups: [
            { name: 'react', test: /node_modules[\\/](react|react-dom|scheduler|react-router|@tanstack)[\\/]/ },
            { name: 'editor', test: /node_modules[\\/](@tiptap|prosemirror-[a-z-]+|orderedmap|rope-sequence|w3c-keyname|linkifyjs)[\\/]/ },
            // Prettier formats code blocks and is large, so it stays in its own chunks, loaded the first time it's needed.
            { name: 'vendor', test: /^(?!.*[\\/]prettier[\\/]).*node_modules[\\/]/ },
          ],
        },
      },
    },
  },
  server: {
    fs: { allow: ['..'] },
    proxy: {
      '/api': 'http://127.0.0.1:8000',
      '/mcp': 'http://127.0.0.1:8000',
    },
  },
})
