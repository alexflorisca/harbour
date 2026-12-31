import { expect, test } from '@playwright/test'

// Adding an Outlook account by typing a code at Microsoft, and taking it off again. The server's answers are pretended.

test('an Outlook account is added with a code, turned off and disconnected', async ({ page }) => {
  const account = { id: 'ms-1', kind: 'outlook', email: 'robin@outlook.example', name: 'Robin', label: '', on: true, error: null, can_act: true }
  let accounts: (typeof account)[] = []
  let own = false
  let typed = false
  const outlook = () => ({ configured: true, own, can_set_up: true, redirect_uri: 'http://localhost/back' })
  await page.route('**/api/mailboxes', (r) => r.fulfill({ json: { accounts, outlook: outlook() } }))
  await page.route('**/api/mailboxes/outlook/client', (r) => {
    own = r.request().method() === 'PUT'
    return r.fulfill({ status: 204 })
  })
  await page.route('**/api/mailboxes/outlook/connect', (r) =>
    r.fulfill({ json: { id: 'one', code: 'ABCD-1234', url: 'https://microsoft.com/devicelogin' } }),
  )
  await page.route('**/api/mailboxes/outlook/connect/one', (r) => {
    if (typed) accounts = [account]
    return r.fulfill({ json: { done: typed, account: typed ? account : null } })
  })
  await page.route('**/api/mailboxes/ms-1/on', (r) => {
    accounts = [{ ...account, on: false }]
    return r.fulfill({ json: accounts[0] })
  })
  await page.route('**/api/mailboxes/ms-1', (r) => {
    accounts = []
    return r.fulfill({ status: 204 })
  })
  await page.goto('/settings?tab=connections')

  const add = page.getByRole('button', { name: 'Add an Outlook account' })
  await page.getByRole('button', { name: 'Use your own Microsoft registration' }).click()
  await page.getByLabel('Application (client) ID').fill('00001111-aaaa-2222-bbbb-3333cccc4444')
  await page.locator('form', { has: page.getByLabel('Application (client) ID') }).getByRole('button', { name: 'Save' }).click()
  await page.getByRole('button', { name: 'Change your Microsoft registration' }).click()
  await page.getByRole('button', { name: 'Use Harbour’s', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Use your own Microsoft registration' })).toBeVisible()
  await add.click()
  await expect(page.getByText('ABCD-1234')).toBeVisible()
  await expect(page.getByRole('link', { name: 'Open Microsoft' })).toHaveAttribute('href', 'https://microsoft.com/devicelogin')
  typed = true
  const reading = page.getByRole('switch', { name: 'Read mail from robin@outlook.example' })
  await expect(reading).toBeChecked({ timeout: 10_000 })
  await expect(page.getByText('ABCD-1234')).toHaveCount(0)

  await reading.click()
  await page.getByRole('button', { name: 'Turn off', exact: true }).click()
  await expect(reading).not.toBeChecked()
  await page.getByRole('button', { name: 'Disconnect robin@outlook.example' }).click()
  await page.getByRole('button', { name: 'Disconnect', exact: true }).last().click()
  await expect(reading).toHaveCount(0)
})
