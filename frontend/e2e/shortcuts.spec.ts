import { expect, test, type Page } from '@playwright/test'

// Getting about with the keyboard. Gmail is pretended.

const menu = (page: Page) => page.getByRole('dialog', { name: 'Keyboard shortcuts' })
const shot = async (page: Page, name: string) => {
  if (!process.env.SHOTS) return
  await page.waitForTimeout(500)
  await page.screenshot({ path: `${process.env.SHOTS}/${name}.png` })
}

for (const [system, platform, mod, held, others] of [
  ['a Mac', 'MacIntel', 'Meta', '⌘', 'Ctrl+'],
  ['Windows', 'Win32', 'Control', 'Ctrl+', '⌘'],
  ['Linux', 'Linux x86_64', 'Control', 'Ctrl+', '⌘'],
] as const)
  test(`the shortcuts menu names the keys of ${system}`, async ({ page }) => {
    await page.addInitScript((p) => Object.defineProperty(navigator, 'platform', { get: () => p }), platform)
    await page.goto('/tasks')
    await expect(page.getByPlaceholder(/^New task/)).toBeVisible()
    // Even while typing.
    await page.getByPlaceholder(/^New task/).focus()
    await page.keyboard.press(`${mod}+Shift+Slash`)
    await expect(menu(page).getByText(`${held}K`, { exact: true })).toBeVisible()
    await expect(menu(page)).not.toContainText(others)
    await shot(page, `menu-${platform}`)
    await page.keyboard.press(`${mod}+Shift+Slash`)
    await expect(menu(page)).toHaveCount(0)
  })

test('G and a letter goes to a page, and the letter does nothing else there', async ({ page }) => {
  await page.goto('/home')
  await expect(page.getByRole('button', { name: 'Search' }).first()).toBeVisible()
  for (const [key, path] of [
    ['t', '/tasks'],
    ['c', '/calendar'],
    ['o', '/contacts'],
    ['b', '/notebooks'],
    ['s', '/settings'],
    ['h', '/home'],
    ['e', '/email'],
  ]) {
    await page.keyboard.press('g')
    await page.keyboard.press(key)
    await expect(page).toHaveURL(new RegExp(`${path}$`))
  }
  await page.keyboard.press('g')
  await page.keyboard.press('n')
  await expect(page).toHaveURL(/view=notes$/)

  // From the menu itself, which goes away.
  await page.keyboard.press('?')
  await expect(menu(page)).toBeVisible()
  await page.keyboard.press('g')
  await page.keyboard.press('t')
  await expect(page).toHaveURL(/\/tasks$/)
  await expect(menu(page)).toHaveCount(0)

  // Words typed are only words.
  const box = page.getByPlaceholder(/^New task/)
  await box.click()
  await page.keyboard.type('gh nx')
  await expect(box).toHaveValue('gh nx')
  await expect(page).toHaveURL(/\/tasks$/)
})

test('tasks are added, moved through, opened and ticked by key', async ({ page, request }) => {
  for (const text of ['Varnish oars', 'Patch sail', 'Coil rope']) await request.post('/api/tasks', { data: { text, list: 'keys' } })
  await page.goto('/tasks?list=keys')
  const rows = page.locator('main [data-row]:visible')
  await expect(rows).toHaveCount(3)
  const [first, second] = await rows.allInnerTexts()
  const focused = page.locator('[data-row]:focus')

  await page.keyboard.press('j')
  await expect(focused).toHaveText(first)
  await page.keyboard.press('j')
  await expect(focused).toHaveText(second)
  await page.keyboard.press('k')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowUp')
  await expect(focused).toHaveText(first)
  await shot(page, 'tasks')

  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('x')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(rows).toHaveCount(3)

  // The next one is ready once this one goes.
  await page.keyboard.press('x')
  await expect(rows).toHaveCount(2)
  await expect(focused).toHaveText(second)

  await page.keyboard.press('n')
  await expect(page.getByPlaceholder(/^New task/)).toBeFocused()
  await expect(page.getByPlaceholder(/^New task/)).toHaveValue('')
})

test('an open task goes from a person to their number, and to the trash', async ({ page, request }) => {
  await request.post('/api/contacts/own', { data: { name: 'Odette Marsh', org: '', phones: ['07700 900123'], emails: [] } })
  await request.post('/api/tasks', { data: { text: 'Thank Odette Marsh', list: 'bin' } })
  await page.goto('/tasks?list=bin')
  const row = page.locator('main [data-row]:visible')
  await expect(row).toHaveCount(1)
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  const sheet = page.getByRole('dialog')
  const person = sheet.getByRole('link', { name: 'Odette Marsh', exact: true })
  const number = sheet.getByRole('link', { name: '07700 900123' })
  await expect(number).toBeVisible()
  await page.keyboard.press('ArrowDown')
  await expect(person).toBeFocused()
  await page.keyboard.press('ArrowRight')
  await expect(number).toBeFocused()
  await page.keyboard.press('ArrowLeft')
  await expect(person).toBeFocused()

  // In a box it only deletes what was typed.
  const box = sheet.getByPlaceholder('Add a subtask')
  await box.fill('Buy card')
  await page.keyboard.press('Control+Backspace')
  await expect(box).toHaveValue('Buy ')
  await box.fill('')
  await person.focus()
  await page.keyboard.press('Control+Backspace')
  await expect(sheet).toHaveCount(0)
  await expect(row).toHaveCount(0)
  await page.getByRole('button', { name: 'Undo' }).click()
  await expect(row).toHaveCount(1)
})

test('the calendar changes view and moves on by key', async ({ page }) => {
  await page.goto('/calendar')
  const on = (name: string) => expect(page.getByRole('tab', { name })).toHaveAttribute('aria-selected', 'true')
  await on('Upcoming')
  await page.keyboard.press('w')
  await on('Week')
  await page.keyboard.press('d')
  await on('Day')
  const today = page.getByRole('button', { name: 'Today', exact: true })
  await expect(today).toHaveCount(0)
  await page.keyboard.press('Shift+ArrowRight')
  await expect(today).toBeVisible()
  await on('Day')
  await page.keyboard.press('t')
  await expect(today).toHaveCount(0)
  await on('Day')

  // ← and → go along the views, and stop at the ends.
  for (const view of ['Week', 'Month', 'Month']) {
    await page.keyboard.press('ArrowRight')
    await on(view)
  }
  for (const view of ['Week', 'Day', 'Upcoming', 'Upcoming']) {
    await page.keyboard.press('ArrowLeft')
    await on(view)
  }
  await page.keyboard.press('m')
  await on('Month')
  // With a day picked they go from day to day.
  await page.keyboard.press('ArrowDown')
  for (let n = 0; n < 8; n++) await page.keyboard.press('ArrowRight')
  await on('Month')
})

test('emails are read one after another, answered and archived by key', async ({ page }) => {
  const at = new Date().toISOString()
  const thread = (n: number) => ({
    id: `18c1f0a2b3c4d5e${n}`,
    subject: `Mooring ${n}`,
    sender: `Sender ${n}`,
    address: `sender${n}@example.com`,
    at,
    starred: false,
    later: false,
    account_id: 'main',
    link: `https://mail.google.com/mail/u/0/#all/18c1f0a2b3c4d5e${n}`,
  })
  const threads = [1, 2, 3].map(thread)
  const archived: string[] = []
  await page.route('**/api/mail', (r) =>
    r.fulfill({
      json: {
        granted: true,
        can_act: true,
        refreshed_at: at,
        later: [],
        new: [],
        feed: [],
        paper: [],
        important: threads
          .filter((t) => !archived.includes(t.id))
          .map((t) => ({
            ...t,
            box: 'important',
            snippet: 'Hello',
            senders: [t.sender],
            count: 1,
            unread: false,
            answered: false,
            attachments: false,
            unsubscribe: null,
            unsubscribed: false,
            dealt_with: false,
          })),
      },
    }),
  )
  await page.route('**/api/mail/threads/*', (r) => {
    const t = threads.find((t) => r.request().url().includes(t.id))!
    return r.fulfill({
      json: {
        ...t,
        mailing: null,
        can_act: true,
        in_inbox: true,
        waiting: false,
        trashed: false,
        spam: false,
        labels: [],
        messages: [
          {
            id: `m-${t.id}`,
            from: t.sender,
            address: t.address,
            to: 'me',
            at,
            text: 'Hello',
            html: '<p>Hello from the pier</p>',
            files: [],
            mine: false,
            unread: false,
            answer: { to: [{ name: t.sender, address: t.address }], others: [] },
          },
        ],
      },
    })
  })
  await page.route('**/api/mail/archive', (r) => {
    archived.push(...(r.request().postDataJSON().ids ?? []))
    return r.fulfill({ json: {} })
  })
  await page.goto('/email')
  await expect(page.locator('main [data-row]:visible')).toHaveCount(3)
  const email = (n: number) => page.getByRole('dialog', { name: `Mooring ${n}` })

  await page.keyboard.press('j')
  await page.keyboard.press('Enter')
  await expect(email(1)).toBeVisible()
  await page.keyboard.press('j')
  await expect(email(2)).toBeVisible()
  await expect(email(1)).toHaveCount(0)

  // A click in the message, which is in a frame, doesn't lose the keys.
  await email(2).frameLocator('iframe').getByText('Hello from the pier').click()
  await page.keyboard.press('k')
  await expect(email(1)).toBeVisible()
  await expect(email(2)).toHaveCount(0)

  // It's all in sight, so ↓ has nothing to scroll and goes to the buttons under it.
  await page.keyboard.press('ArrowDown')
  await expect(email(1).getByRole('button', { name: 'Reply', exact: true })).toBeFocused()

  // Escape closes one thing at a time: the menu here, and the email stays.
  await email(1).getByRole('button', { name: 'More' }).click()
  await expect(page.getByRole('menu')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.getByRole('menu')).toHaveCount(0)
  await expect(email(1)).toBeVisible()

  // While answering, letters are only letters.
  await page.keyboard.press('r')
  await expect(email(1).getByRole('textbox').last()).toBeFocused()
  await page.keyboard.type('jet')
  await expect(email(1)).toContainText('jet')
  await expect(email(2)).toHaveCount(0)

  // Escape puts the answer away, then closes the email, and what was typed is there again next time.
  await page.keyboard.press('Escape')
  await expect(email(1).getByRole('textbox')).toHaveCount(0)
  await email(1).frameLocator('iframe').getByText('Hello from the pier').click()
  await expect.poll(() => page.evaluate(() => document.activeElement?.tagName)).not.toBe('IFRAME')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.locator('main [data-row]:visible').first().click()
  await expect(email(1).getByRole('textbox', { name: 'Reply' })).toHaveValue('jet')
  await email(1).getByRole('button', { name: 'Cancel' }).click()
  await expect(email(1).getByRole('textbox')).toHaveCount(0)
  await page.goBack()
  await expect(page.getByRole('dialog')).toHaveCount(0)

  await page.locator('main [data-row]:visible').nth(1).focus()
  await page.keyboard.press('e')
  await expect(page.locator('main [data-row]:visible')).toHaveCount(2)
  await expect(page.locator('[data-row]:focus')).toContainText('Mooring 3')
})

test('making the page smaller on a keyboard with - where / would be doesn’t open the shortcuts', async ({ page }) => {
  await page.goto('/tasks')
  await expect(page.getByRole('heading', { name: 'Tasks', exact: true })).toBeVisible()
  const press = (key: string, shiftKey = false) =>
    page.evaluate(
      ([key, shiftKey]) => {
        window.dispatchEvent(
          new KeyboardEvent('keydown', {
            key: key as string,
            code: 'Slash',
            ctrlKey: true,
            metaKey: true,
            shiftKey: shiftKey as boolean,
            bubbles: true,
          }),
        )
      },
      [key, shiftKey] as const,
    )
  await press('-')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await press('/')
  await expect(page.getByRole('dialog', { name: 'Keyboard shortcuts' })).toBeVisible()
})

test('the arrows go up and down through contacts', async ({ page, request }) => {
  for (const name of ['Ada Tern', 'Bram Tern', 'Cleo Tern'])
    await request.post('/api/contacts/own', { data: { name, org: '', phones: [], emails: [] } })
  await page.goto('/contacts')
  const rows = page.locator('main [data-row]:visible')
  await expect(rows.filter({ hasText: 'Tern' })).toHaveCount(3)
  const names = await rows.allInnerTexts()
  const focused = page.locator('[data-row]:focus')

  // Nothing is picked yet, so ↑ has nowhere to go and ↓ takes the first.
  await page.keyboard.press('ArrowUp')
  await expect(focused).toHaveCount(0)
  await page.keyboard.press('ArrowDown')
  await expect(focused).toHaveText(names[0])
  await page.keyboard.press('ArrowDown')
  await expect(focused).toHaveText(names[1])
  await shot(page, 'contacts')

  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: names[1] })).toBeVisible()
  // The list stays put under what is open, and carries on from there.
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.keyboard.press('ArrowUp')
  await expect(focused).toHaveText(names[0])
})

test('shortcuts are changed in Settings, and work and are shown everywhere at once', async ({ page, request }) => {
  await page.goto('/home')
  await expect(page.getByRole('button', { name: 'Search' }).first()).toBeVisible()
  await page.keyboard.press('?')
  await menu(page).getByRole('link', { name: 'Change shortcuts' }).click()
  await expect(page).toHaveURL(/tab=keyboard$/)
  const recorder = page.getByPlaceholder('Press the keys')

  // One that's taken says by what, and nothing happens but that.
  await page.getByRole('button', { name: /^New task: / }).click()
  await expect(recorder).toBeFocused()
  await page.keyboard.press('Control+k')
  await expect(page.getByRole('status').filter({ hasText: 'Search everything' })).toBeVisible()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.keyboard.press('Control+j')
  await expect(recorder).toHaveCount(0)
  await expect(page.getByRole('button', { name: /^New task: .*J\. Change/ })).toBeFocused()
  await shot(page, 'settings-keyboard')

  // A letter after G, and G itself stays as it is.
  await page.getByRole('button', { name: /^Notebooks: / }).click()
  await page.keyboard.press('g')
  await expect(page.getByRole('status').filter({ hasText: 'G comes first' })).toBeVisible()
  await page.keyboard.press('z')
  await expect(recorder).toHaveCount(0)
  await expect
    .poll(async () => (await (await request.get('/api/settings')).json()).shortcuts)
    .toEqual({ 'app.task': ['⌘J'], 'go.b': ['Z'] })

  // On another computer, too.
  await page.evaluate(() => localStorage.clear())
  await page.goto('/home')
  await expect(page.getByRole('button', { name: 'Search' }).first()).toBeVisible()
  await expect.poll(() => page.evaluate(() => localStorage.getItem('shortcuts'))).toContain('go.b')
  await page.keyboard.press('Alt+t')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.keyboard.press('Control+j')
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page.locator('input:focus')).toHaveCount(0)
  await page.keyboard.press('g')
  await page.keyboard.press('z')
  await expect(page).toHaveURL(/\/notebooks$/)

  await page.goto('/settings?tab=keyboard')
  await page.getByRole('button', { name: /^Notebooks: / }).click()
  await page.keyboard.press('Escape')
  await expect(recorder).toHaveCount(0)
  await page.getByRole('button', { name: 'Put back all the usual shortcuts' }).click()
  await expect(page.getByRole('button', { name: /^New task: Alt\+T|^New task: ⌥T/ })).toBeVisible()
  await expect.poll(async () => (await (await request.get('/api/settings')).json()).shortcuts).toBeNull()
})

test('a new note starts with ⌘N in a window of its own, and with Option N anywhere', async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(navigator, 'userAgent', { get: () => 'RecallMac' }))
  for (const keys of ['Control+n', 'Alt+n']) {
    await page.goto('/home')
    await expect(page.getByRole('button', { name: 'Search' }).first()).toBeVisible()
    await page.keyboard.press(keys)
    await expect(page.locator('.ProseMirror')).toBeVisible()
  }
  await page.goto('/settings?tab=keyboard')
  await expect(page.getByRole('button', { name: /^New note: / })).toHaveCount(2)
  await expect(page.getByText('Your browser keeps')).toHaveCount(0)
})

test('the line around what has the focus is one colour from the first frame', async ({ page }) => {
  await page.goto('/tasks')
  await expect(page.getByRole('heading', { name: 'Tasks' }).first()).toBeVisible()
  await page.keyboard.press('Tab')
  const colours = await page.evaluate(async () => {
    const seen: string[][] = []
    for (const el of [...document.querySelectorAll<HTMLElement>('button, a')].filter((e) => e.checkVisibility()).slice(0, 15)) {
      el.focus()
      const frames = new Set<string>()
      for (let i = 0; i < 6; i++) {
        await new Promise(requestAnimationFrame)
        frames.add(getComputedStyle(el).outlineColor)
      }
      seen.push([...frames])
    }
    return seen
  })
  expect(colours.length).toBeGreaterThan(5)
  expect(colours.filter((c) => c.length > 1)).toEqual([])
})
