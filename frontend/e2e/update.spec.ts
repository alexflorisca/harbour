import { expect, test, type Page } from '@playwright/test'
import { readFileSync, writeFileSync } from 'node:fs'
import { editor, startNote } from './helpers'

const PAGE = 'dist/index.html'
const WORKER = 'dist/sw.js'
const built = { page: readFileSync(PAGE, 'utf8'), worker: readFileSync(WORKER, 'utf8') }

const build = /name="build" content="(\w+)"/.exec(built.page)![1]

/** Puts a new version on the server: the same app under another build's name. */
function release(name: string) {
  writeFileSync(PAGE, built.page.replaceAll(build, name))
  writeFileSync(WORKER, built.worker.replaceAll(build, name))
}
test.afterEach(() => {
  writeFileSync(PAGE, built.page)
  writeFileSync(WORKER, built.worker)
})

const version = (page: Page, name: string) => page.locator(`meta[name="build"][content="${name}"]`)
/** The new version is on the device, whether or not it shows yet. */
const arrived = (page: Page, name: string) =>
  expect
    .poll(() => page.evaluate((n) => caches.has(`shell-${n}`).then((has) => has && !!navigator.serviceWorker.controller), name))
    .toBe(true)

/** Opens the app with its first version on the device. */
async function installed(page: Page, path = '/') {
  await page.goto(path)
  await expect.poll(() => page.evaluate(() => !!navigator.serviceWorker.controller)).toBe(true)
}

/** Leaves the app for another and comes back, as a phone does without opening it anew. */
const leaveAndReturn = (page: Page) =>
  page.evaluate(() => {
    for (const state of ['hidden', 'visible']) {
      Object.defineProperty(document, 'visibilityState', { value: state, configurable: true })
      document.dispatchEvent(new Event('visibilitychange'))
    }
  })

test('a new version shows by itself on the first opening', async ({ page }) => {
  await installed(page)
  release('opened')
  await page.goto('/')
  await expect(version(page, 'opened')).toBeAttached()
})

test('the old version stays in sight until the new one is drawn', async ({ page }) => {
  await installed(page)
  await page.addInitScript(() =>
    window.addEventListener('pagereveal', (e) => {
      const held = !!(e as Event & { viewTransition?: object }).viewTransition
      if (held) document.documentElement.dataset.held = 'true'
    }),
  )
  release('held')
  await leaveAndReturn(page)
  await expect(version(page, 'held')).toBeAttached()
  await expect(page.locator('html[data-held]')).toBeAttached()
  // It lets go once the new one is up.
  const holding = () => document.getAnimations().some((a) => (a.effect as KeyframeEffect).pseudoElement?.startsWith('::view-transition'))
  await expect.poll(() => page.evaluate(holding)).toBe(false)
})

test('a new version shows on coming back to an app that was never closed', async ({ page }) => {
  await installed(page)
  release('returned')
  await leaveAndReturn(page)
  await expect(version(page, 'returned')).toBeAttached()
})

test('a new version waits for what is being typed, then shows at the next page', async ({ page }) => {
  const word = `update${Date.now()}`
  await installed(page)
  await startNote(page)
  const body = await editor(page)
  await body.pressSequentially(`${word} half a sent`)
  release('waited')
  await leaveAndReturn(page)
  await arrived(page, 'waited')
  await body.pressSequentially('ence')
  await page.waitForTimeout(1000)
  await expect(version(page, 'waited')).not.toBeAttached()
  await expect(body).toContainText(`${word} half a sentence`)

  await page.getByRole('complementary').getByRole('button', { name: 'Tasks', exact: true }).last().click()
  await expect(version(page, 'waited')).toBeAttached()
  await expect(page).toHaveURL(/tasks/)
  const { items } = await (await page.request.get(`/api/items?q=${word}`)).json()
  expect(items).toHaveLength(1)
})
