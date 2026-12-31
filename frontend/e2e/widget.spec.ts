import { expect, test, type Page } from '@playwright/test'

/** The page inside the Android app. `first` is what was tapped to start it: a widget's action, or the address a notification leads to.
 * `tap` taps a widget later. Notes whether Home was ever drawn. */
async function inApp(page: Page, first?: string) {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.addInitScript((first) => {
    const w = window as unknown as Record<string, unknown>
    const kept = first && !sessionStorage.getItem('tapped') ? [first] : []
    sessionStorage.setItem('tapped', '1')
    w.androidBridge = { postMessage: () => {} }
    w.Capacitor = {
      PluginHeaders: ['QuickAction', 'Alerts', 'LocalNotifications'].map((name) => ({
        name,
        methods: [
          { name: 'addListener', rtype: 'callback' },
          ...['removeListener', 'checkPermissions', 'shown'].map((method) => ({ name: method, rtype: 'promise' })),
        ],
      })),
      nativePromise: (_plugin: string, method: string) =>
        new Promise<void>((done) =>
          setTimeout(() => {
            if (method === 'shown') w.shownAt = location.pathname
            done()
          }, 20),
        ),
      nativeCallback: (plugin: string, _method: string, { eventName }: { eventName: string }, heard: (e: unknown) => void) => {
        if (plugin === 'QuickAction') w.tap = (action: string) => heard({ action })
        const forThis = plugin === 'Alerts' ? eventName === 'open' && first?.startsWith('/') : plugin === 'QuickAction' && !first?.startsWith('/')
        if (forThis) setTimeout(() => kept.splice(0).forEach((tap) => heard({ action: tap, url: tap })), 10)
        return Promise.resolve('1')
      },
    }
    const look = () => {
      const stage = document.querySelector<HTMLElement>('[data-stage]')?.dataset.stage
      if (stage && stage !== 'page') w.sawHome = true
      requestAnimationFrame(look)
    }
    requestAnimationFrame(look)
  }, first)
}
const sawHome = (page: Page) => page.evaluate(() => !!(window as unknown as { sawHome?: boolean }).sawHome)

/** Opens the app by a tap, on a phone that has been signed in, so it opens on what it kept. */
async function startedBy(page: Page, tap: string) {
  await page.goto('/home')
  await expect(page.locator('[data-stage="home"]')).toBeVisible()
  await page.waitForTimeout(1500)
  const app = await page.context().newPage()
  await inApp(app, tap)
  return app
}

for (const [what, tap] of [['a widget’s page', 'go.tasks'], ['what a notification is about', '/tasks?task=abc']]) {
  test(`${what} is the first thing the app shows, with Home a step back`, async ({ page }) => {
    const app = await startedBy(page, tap)
    await app.goto('/')
    await expect(app.getByRole('heading', { name: 'Tasks', exact: true })).toBeVisible()
    expect(await sawHome(app)).toBe(false)

    await app.goBack()
    await expect(app).toHaveURL(/\/home$/)
    await expect(app.locator('[data-stage="home"]')).toBeVisible()
  })
}

const newNotes = async (page: Page) => {
  const made: string[] = []
  await page.route('**/api/items', async (route) => {
    if (route.request().method() === 'POST') made.push(route.request().url())
    await route.fallback()
  })
  return made
}

test('a new note is the first thing the app shows', async ({ page }) => {
  const app = await startedBy(page, 'note')
  const made = await newNotes(app)
  await app.goto('/')
  await expect(app.locator('.ProseMirror')).toBeVisible()
  expect(await sawHome(app)).toBe(false)
  expect(made).toHaveLength(1)
})

test('a new note that takes long shows Home meanwhile, and is made once', async ({ page }) => {
  const app = await startedBy(page, 'note')
  await app.route('**/api/items', async (route) => {
    if (route.request().method() === 'POST') await new Promise((r) => setTimeout(r, 3000))
    await route.fallback()
  })
  const made = await newNotes(app)
  await app.goto('/')
  await expect(app.locator('[data-stage="home"]')).toBeVisible()
  await expect(app.locator('.ProseMirror')).toBeVisible()
  expect(made).toHaveLength(1)
})

test('a tap while the app is open changes the page without motion, and says when it is up', async ({ page }) => {
  await inApp(page)
  await page.goto('/')
  await expect(page.locator('[data-stage="home"]')).toBeVisible()
  const stage = await page.evaluate(() => {
    ;(window as unknown as { tap: (a: string) => void }).tap('go.tasks')
    return document.querySelector<HTMLElement>('[data-stage]')!.dataset.stage
  })
  expect(stage).toBe('page')
  await expect(page.getByRole('heading', { name: 'Tasks', exact: true })).toBeVisible()
  await expect.poll(() => page.evaluate(() => (window as unknown as { shownAt?: string }).shownAt)).toBe('/tasks')
})

test('a question typed on the home screen is written in Ask, not sent', async ({ page }) => {
  await page.route('**/api/settings', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: { ...(await res.json()), ask: 'claude' } })
  })
  const app = await startedBy(page, 'ask.When is the dentist?')
  let sent = false
  await app.route('**/api/ask*', (route) => ((sent = true), route.abort()))
  await app.goto('/')
  await expect(app.locator('textarea, input').filter({ visible: true }).first()).toHaveValue('When is the dentist?')
  // An update to the app can load it again straight away.
  await app.reload()
  await expect(app.locator('textarea, input').filter({ visible: true }).first()).toHaveValue('When is the dentist?')
  expect(sent).toBe(false)
  await page.unrouteAll({ behavior: 'ignoreErrors' })
})
