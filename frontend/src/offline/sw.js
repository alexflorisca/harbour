/**
 * Keeps the app itself on the device, so it opens without waiting for the server, and opens with no connection.
 * vite.config.ts fills in the build and its files and writes this to dist/sw.js. Data is not kept here: that is
 * saved.ts. Requests to the API pass straight through, apart from pictures, which are kept to show while offline.
 */
const BUILD = '__BUILD__'
const SHELL = `shell-${BUILD}`
const FILES = __FILES__
const PICTURES = 'pictures'
const MOST_PICTURES = 400
const BIGGEST_PICTURE = 2_000_000
// Answers vary by Origin, which a script tag sends and the install below doesn't, but the files are the same.
const ANY = { ignoreVary: true }

self.addEventListener('install', (e) => {
  e.waitUntil(
    (async () => {
      const page = await fetch('/', { cache: 'no-cache' })
      // Between two builds the page may not be the one these files belong to: fail, and the browser tries again.
      if (!page.ok) throw new Error(`the page: ${page.status}`)
      if (!(await page.clone().text()).includes(`content="${BUILD}"`)) throw new Error('another build')
      const shell = await caches.open(SHELL)
      await Promise.all(
        FILES.map(async (f) => {
          // A file that hasn't changed since the last build is already here.
          const res = (await caches.match(f, ANY)) ?? (await fetch(f))
          if (!res.ok) throw new Error(`${f}: ${res.status}`)
          await shell.put(f, res)
        }),
      )
      await shell.put('/', page)
      await self.skipWaiting()
    })(),
  )
})

self.addEventListener('activate', (e) => {
  e.waitUntil(
    (async () => {
      // The build before this one stays, as the app may still be open on it and load more of its files.
      const older = (await caches.keys()).filter((k) => k.startsWith('shell-') && k !== SHELL)
      await Promise.all(older.slice(0, -1).map((k) => caches.delete(k)))
      await self.clients.claim()
    })(),
  )
})

// Which build this worker opens the app with, for a page to compare with its own.
self.addEventListener('message', (e) => e.data === 'build' && e.ports[0].postMessage(BUILD))

const isPage = (url) => !/^\/(api|mcp)(\/|$)/.test(url.pathname) && !url.pathname.startsWith('/_') && !/\.[a-z0-9]+$/i.test(url.pathname)

self.addEventListener('fetch', (e) => {
  const { request } = e
  const url = new URL(request.url)
  if (request.method !== 'GET' || url.origin !== self.location.origin) return
  if (request.mode === 'navigate') {
    if (!isPage(url)) return
    e.respondWith(caches.open(SHELL).then(async (shell) => (await shell.match('/', ANY)) ?? fetch(request)))
    e.waitUntil(freshen())
  } else if (url.pathname.startsWith('/assets/') || FILES.includes(url.pathname)) {
    e.respondWith(asset(request))
  } else if (url.pathname.startsWith('/api/') && request.destination === 'image') {
    e.respondWith(picture(e))
  }
})

/** Looks for a new build each time the app opens. The page's headers can change without one, so they're kept fresh. */
async function freshen() {
  try {
    const page = await fetch('/', { cache: 'no-cache' })
    const shell = await caches.open(SHELL)
    const kept = await shell.match('/', ANY)
    if (page.ok && kept && (await page.clone().text()) === (await kept.text())) await shell.put('/', page)
    else if (page.ok) await self.registration.update()
  } catch {
    /* no connection: what is here will do */
  }
}

/** Built files never change under the same name. Those not kept from the start are kept once used. */
async function asset(request) {
  const kept = await caches.match(request, ANY)
  if (kept) return kept
  const res = await fetch(request)
  if (res.ok) await (await caches.open(SHELL)).put(request, res.clone())
  return res
}

async function picture(e) {
  const kept = await caches.open(PICTURES)
  try {
    const res = await fetch(e.request)
    if (res.status === 200 && Number(res.headers.get('content-length') ?? Infinity) < BIGGEST_PICTURE) {
      const copy = res.clone()
      e.waitUntil(keepPicture(kept, e.request, copy).catch(() => {}))
    }
    return res
  } catch (error) {
    const old = await kept.match(e.request, ANY)
    if (old) return old
    throw error
  }
}

async function keepPicture(kept, request, response) {
  // Again at the end of the list, which is trimmed from the front.
  await kept.delete(request, ANY)
  await kept.put(request, response)
  const all = await kept.keys()
  await Promise.all(all.slice(0, Math.max(0, all.length - MOST_PICTURES)).map((k) => kept.delete(k)))
}
