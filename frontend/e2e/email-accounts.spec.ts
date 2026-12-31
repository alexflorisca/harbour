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

test('an account with a password is added, its folders made and its password changed', async ({ page }) => {
  const account = { id: 'im-1', kind: 'imap', email: 'robin@me.example', name: 'Example Mail', label: '', on: true, error: null, can_act: true }
  let accounts: object[] = []
  let missing = ['Archive']
  const asked: Record<string, unknown>[] = []
  const example = { id: 'example', name: 'Example Mail', domains: ['me.example'], how: 'Make an app password first.', link: '' }
  await page.route('**/api/mailboxes', (r) =>
    r.fulfill({
      json: {
        accounts,
        outlook: { configured: true, own: false, can_set_up: true, redirect_uri: '' },
        providers: [
          { ...example, imap: ['imap.me.example', 993], smtp: ['smtp.me.example', 587], own: null },
          { id: 'icloud', name: 'iCloud', domains: ['icloud.example'], how: '', link: '', imap: ['imap.icloud.example', 993], smtp: ['smtp.icloud.example', 587], own: null },
          { id: 'zoho', name: 'Zoho', domains: ['zoho.example'], how: '', link: '', imap: ['imap.zoho.example', 993], smtp: ['smtp.zoho.example', 465], own: ['imappro.zoho.example', 'smtppro.zoho.example'] },
        ],
      },
    }),
  )
  await page.route('**/api/mailboxes/imap', (r) => {
    const body = r.request().postDataJSON()
    asked.push(body)
    if (body.password === 'wrong') return r.fulfill({ status: 400, json: { detail: 'Example Mail didn’t accept that password' } })
    if (body.imap?.host === '127.0.0.1' && !body.certificate) return r.fulfill({ json: { account: null, certificate: 'ab'.repeat(32) } })
    accounts = [account]
    return r.fulfill({ json: { account, certificate: null } })
  })
  await page.route('**/api/mailboxes/im-1/folders', (r) => {
    if (r.request().method() === 'GET') return r.fulfill({ json: { missing } })
    missing = []
    return r.fulfill({ status: 204 })
  })
  await page.goto('/settings?tab=connections')
  await page.getByRole('button', { name: 'Add another provider' }).click()
  const form = page.getByRole('dialog', { name: 'Add an email account' })

  // An address it doesn't know: the servers are asked for, and one on this computer has to be trusted first.
  await form.getByLabel('Email address').fill('robin@home.example')
  await form.getByLabel('Password').fill('secret')
  const connect = form.getByRole('button', { name: 'Connect' })
  await expect(connect).toBeDisabled()
  await form.getByLabel('Reading (IMAP) server').fill('127.0.0.1')
  await form.getByLabel('Sending (SMTP) server').fill('127.0.0.1')
  await connect.click()
  await page.getByRole('alertdialog', { name: 'Trust this mail app?' }).getByRole('button', { name: 'Cancel' }).click()
  await expect(form).toBeVisible()
  expect(asked).toHaveLength(1)

  // On a domain of one's own, iCloud asks for the iCloud address, and Zoho has other servers.
  const pick = async (name: string) => {
    await form.getByRole('button', { name: 'Who it’s with' }).click()
    await page.getByRole('menu').getByText(name, { exact: true }).click()
  }
  await pick('iCloud')
  await expect(connect).toBeDisabled()
  await form.getByLabel('Your iCloud address').fill('robin@icloud.example')
  await expect(connect).toBeEnabled()
  await pick('Zoho')
  await form.getByRole('button', { name: 'Change the servers' }).click()
  await expect(form.getByLabel('Reading (IMAP) server')).toHaveValue('imappro.zoho.example')
  await expect(form.getByText('only ever given to the servers above')).toBeVisible()
  await pick('Someone else')

  // One it knows takes only the password, and what was typed stays when that is wrong.
  await form.getByLabel('Email address').fill('robin@me.example')
  await expect(form.getByText('Make an app password first.')).toBeVisible()
  await expect(form.getByLabel('Reading (IMAP) server')).toHaveCount(0)
  await form.getByLabel('Password').fill('wrong')
  await connect.click()
  await expect(page.getByText('didn’t accept that password')).toBeVisible()
  await form.getByLabel('Password').fill('right')
  await connect.click()
  await expect(form).toHaveCount(0)
  expect(asked.at(-1)).toEqual({ email: 'robin@me.example', password: 'right', provider: 'example' })

  await page.getByRole('button', { name: 'Make it' }).click()
  await expect(page.getByRole('button', { name: 'Make it' })).toHaveCount(0)

  // Its servers are kept, so a new password is all that's sent.
  await page.getByRole('button', { name: 'Sign in again to robin@me.example' }).click()
  const again = page.getByRole('dialog', { name: 'Sign in again to robin@me.example' })
  await again.getByLabel('Password').fill('newer')
  await again.getByRole('button', { name: 'Connect' }).click()
  await expect(again).toHaveCount(0)
  expect(asked.at(-1)).toEqual({ email: 'robin@me.example', password: 'newer' })
})
