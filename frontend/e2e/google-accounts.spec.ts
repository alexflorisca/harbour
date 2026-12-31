import { expect, test } from '@playwright/test'

// Each Google account is signed in to again, or disconnected, by buttons of its own.

test.use({ viewport: { width: 393, height: 851 }, hasTouch: true, isMobile: true })

const services = Object.fromEntries(['gmail', 'drive', 'calendar'].map((s) => [s, { on: true, granted: true }]))
const account = (id: string, email: string) => ({ id, main: id === 'main', email, label: '', name: '', picture: null, error: null, services })

test('each account has its own buttons, and they act on that account', async ({ page }) => {
  let accounts = [account('main', 'robin@home.example'), account('g-work', 'robin@work.example')]
  const asked: string[] = []
  await page.route('**/api/settings', async (r) => {
    const caps = await (await r.fetch()).json()
    await r.fulfill({ json: { ...caps, gdrive_configured: true, google_linked: accounts.some((a) => a.main) } })
  })
  await page.route('**/api/google/accounts', (r) => r.fulfill({ json: { configured: true, accounts } }))
  await page.route(/\/api\/(google\/accounts|integrations\/google)\/connect/, (r) => {
    const url = new URL(r.request().url())
    asked.push(url.pathname.includes('integrations') ? 'main' : (url.searchParams.get('account') ?? 'new'))
    return r.fulfill({ json: { url: '#' } })
  })
  await page.route('**/api/integrations/gdrive?*', (r) => {
    accounts = accounts.filter((a) => !a.main)
    return r.fulfill({ status: 204 })
  })
  await page.route('**/api/google/accounts/g-work', (r) => {
    accounts = accounts.filter((a) => a.main)
    return r.fulfill({ status: 204 })
  })
  await page.goto('/settings?tab=connections')

  await page.getByRole('button', { name: 'Sign in again to robin@work.example' }).tap()
  await expect.poll(() => asked).toEqual(['g-work'])
  await page.getByRole('button', { name: 'Sign in again to robin@home.example' }).tap()
  await expect.poll(() => asked).toEqual(['g-work', 'main'])
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT })

  // The main one goes, and the other stays where it can be seen.
  await page.getByRole('button', { name: 'Disconnect robin@home.example' }).tap()
  await page.getByRole('button', { name: 'Disconnect', exact: true }).last().tap()
  await page.getByRole('button', { name: 'Keep them' }).tap()
  await expect(page.getByRole('button', { name: 'Connect your main account' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Disconnect robin@home.example' })).toHaveCount(0)

  await page.getByRole('button', { name: 'Disconnect robin@work.example' }).tap()
  await page.getByRole('button', { name: 'Disconnect', exact: true }).last().tap()
  await expect(page.getByRole('button', { name: 'Connect Google', exact: true })).toBeVisible()
})
