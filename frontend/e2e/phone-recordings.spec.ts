import { expect, test, type Page } from '@playwright/test'

/** Harbour as the Android app shows it, on a phone with 3 recordings made before today. Says how the phone was left. */
async function onPhone(page: Page, allows: boolean) {
  await page.addInitScript((allows) => {
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const w = window as any
    const status = { supported: true, on: false, allowed: false, sent: 0, waiting: 0, older: 3, problem: null as string | null }
    w.phone = status
    const replies: Record<string, () => void> = {
      status: () => {},
      turnOn: () => (status.on = status.allowed = allows),
      turnOff: () => (status.on = false),
      sendOlder: () => Object.assign(status, { waiting: 3, older: 0 }),
    }
    w.androidBridge = { postMessage: () => {} }
    w.Capacitor = {
      PluginHeaders: [{ name: 'Recordings', methods: Object.keys(replies).map((name) => ({ name, rtype: 'promise' })) }],
      nativePromise: async (plugin: string, method: string) => {
        if (plugin !== 'Recordings') return undefined
        replies[method]()
        return { ...status }
      },
    }
  }, allows)
  await page.goto('/settings?tab=connections')
}

test('turn on notes from recordings, then add the older ones', async ({ page }) => {
  await onPhone(page, true)
  const on = page.getByRole('switch', { name: 'Make notes from new recordings' })
  await expect(on).not.toBeChecked()
  await expect(page.getByText('from before you turned this on')).toBeHidden()
  await on.click()
  await expect(on).toBeChecked()
  await expect(page.getByText('3 recordings from before you turned this on.')).toBeVisible()
  await page.getByRole('button', { name: 'Add them too' }).click()
  await expect(page.getByText('Sending 3 recordings…')).toBeVisible()
  // The card follows along by itself while there is something to send.
  await page.evaluate(() => Object.assign((window as unknown as { phone: object }).phone, { waiting: 0, sent: 3 }))
  await expect(page.getByText('3 recordings sent so far.')).toBeVisible()
  await on.click()
  await expect(on).not.toBeChecked()
})

test('saying no to Android leaves it off and says why', async ({ page }) => {
  await onPhone(page, false)
  const on = page.getByRole('switch', { name: 'Make notes from new recordings' })
  await on.click()
  await expect(page.getByText('Harbour needs to be allowed to read music and audio')).toBeVisible()
  await expect(on).not.toBeChecked()
})

test('nothing about recordings outside the Android app', async ({ page }) => {
  await page.goto('/settings?tab=connections')
  await expect(
    page
      .getByRole('heading', { name: 'Calendar feed' })
      .or(page.getByRole('heading', { name: 'Google' }))
      .first(),
  ).toBeVisible()
  await expect(page.getByText('Phone recordings')).toBeHidden()
})
