import { expect, test, type Page } from '@playwright/test'

test.use({ viewport: { width: 393, height: 851 }, hasTouch: true, isMobile: true })

/** Opens Harbour as a new library would, until the welcome has been seen. */
async function openNew(page: Page, settings = {}) {
  let welcomed = false
  await page.route('**/api/settings', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: { ...(await res.json()), ...settings, welcomed } })
  })
  await page.route('**/api/settings/welcomed', async (route) => {
    welcomed = true
    await route.fulfill({ status: 204 })
  })
  await page.goto('/')
}
// A page may still be asking as its test ends.
test.afterEach(({ page }) => page.unrouteAll({ behavior: 'ignoreErrors' }))

const welcome = (page: Page) => page.locator('[aria-labelledby="welcome-title"]')

test('someone new is shown round once, and what they choose is kept', async ({ page, request }) => {
  await openNew(page)
  await expect(welcome(page).getByRole('heading', { name: 'Welcome to Harbour' })).toBeVisible()
  await page.getByRole('button', { name: 'Next' }).click()
  await welcome(page).getByRole('button', { name: 'Plants' }).click()
  await expect(welcome(page).getByRole('button', { name: 'Plants' })).toHaveAttribute('aria-pressed', 'false')
  await page.getByRole('button', { name: 'Next' }).click()
  await expect(page.getByRole('button', { name: 'Set up: Google' })).toBeVisible()
  await page.getByRole('button', { name: 'Open Harbour' }).click()
  await expect(welcome(page).getByRole('heading', { name: 'All done. Enjoy.' })).toBeVisible()
  // It goes by itself.
  await expect(welcome(page)).toBeHidden()
  await expect(page.getByRole('heading', { name: /^Good/ })).toBeVisible()
  const places = page.getByRole('navigation', { name: 'Places' })
  await expect(places.getByRole('link', { name: 'Habits' })).toBeVisible()
  await expect(places.getByRole('link', { name: 'Plants' })).toBeHidden()
  await request.put('/api/settings/modules/plants', { data: { on: true } })

  await page.reload()
  await expect(page.getByRole('heading', { name: /^Good/ })).toBeVisible()
  await expect(welcome(page)).toBeHidden()
})

test('it can be skipped at once, and seen again from Settings', async ({ page }) => {
  await openNew(page)
  await page.getByRole('button', { name: 'Skip', exact: true }).click()
  await expect(welcome(page)).toBeHidden()
  await page.goto('/settings?tab=data')
  await expect(welcome(page)).toBeHidden()
  await page.getByRole('link', { name: 'See the welcome again' }).click()
  await expect(welcome(page).getByRole('heading', { name: 'Welcome to Harbour' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(welcome(page)).toBeHidden()
  await expect(page).toHaveURL(/\/home$/)
})

test('connecting Google comes back to where it was left', async ({ page }) => {
  await openNew(page, { gdrive_configured: true })
  let back: string | null = null
  await page.route('**/api/integrations/google/connect*', (route) => {
    back = new URL(route.request().url()).searchParams.get('back')
    return route.fulfill({ json: { url: `${back}&google=connected` } })
  })
  await page.getByRole('button', { name: 'Next' }).click()
  await page.getByRole('button', { name: 'Next' }).click()
  await page.getByRole('button', { name: 'Connect: Google' }).click()
  await page.waitForURL(/google=connected/)
  await expect(welcome(page).getByRole('heading', { name: 'Bring in what you have' })).toBeVisible()
  await page.getByRole('button', { name: 'Open Harbour' }).click()
  await welcome(page).getByRole('heading', { name: 'All done. Enjoy.' }).click()
  await expect(page).toHaveURL(/\/home$/)
})
