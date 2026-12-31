import { expect, test, type Page } from '@playwright/test'

// Opening the app must not flash: no other page, no other colours and no fading in from an empty screen.

test.use({ viewport: { width: 393, height: 851 }, hasTouch: true, isMobile: true, colorScheme: 'light' })

/** Notes, from before the page's own scripts, what is on screen at every frame. */
const watch = (page: Page) =>
  page.addInitScript(() => {
    const seen = ((window as unknown as { seen: unknown[] }).seen = [] as unknown[])
    const look = () => {
      if (document.body)
        seen.push({
          background: getComputedStyle(document.body).backgroundColor,
          note: [...document.querySelectorAll('[data-add-button]')].some((b) => b.textContent?.includes('Note')),
          fading: [...document.querySelectorAll('[data-home] :is(.animate-fade, .animate-enter)')].some((e) => getComputedStyle(e).opacity !== '1'),
        })
      requestAnimationFrame(look)
    }
    requestAnimationFrame(look)
  })
type Seen = { background: string; note: boolean; fading: boolean }[]

test('the app opens on Home at once, in the colours chosen', async ({ page }) => {
  await page.goto('/')
  await expect(page).toHaveURL(/\/home$/)
  await page.evaluate(() => localStorage.setItem('theme', 'dark'))
  // What is kept on the device is saved in a moment.
  await page.waitForTimeout(1500)
  await watch(page)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: /^Good/ })).toBeVisible()
  await page.waitForTimeout(500)
  const seen = (await page.evaluate(() => (window as unknown as { seen: unknown[] }).seen)) as Seen
  expect(seen.length).toBeGreaterThan(5)
  expect([...new Set(seen.map((s) => s.background))]).toEqual(['rgb(14, 14, 17)'])
  expect(seen.some((s) => s.note)).toBe(false)
  expect(seen.some((s) => s.fading)).toBe(false)
})
