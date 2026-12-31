import { devices, expect, test, type Page } from '@playwright/test'
import { createNote, editor } from './helpers'

// Real notes, tasks and people; only the Drive file is pretended.

const shot = async (page: Page, name: string) => {
  if (!process.env.SHOTS) return
  await page.waitForTimeout(400) // the list has opened
  await page.screenshot({ path: `${process.env.SHOTS}/${name}.png` })
}

test.beforeEach(async ({ request }) => {
  const have = (await (await request.get('/api/contacts')).json()) as { name: string }[]
  for (const [name, org] of [
    ['Sarah Example', 'Harbour Heating'],
    ['Sam Reed', ''],
  ])
    if (!have.some((p) => p.name === name))
      expect((await request.post('/api/contacts/own', { data: { name, org, phones: ['07700 900123'], emails: [] } })).ok()).toBeTruthy()
})

test('naming a person and a note on a task, and opening them from it', async ({ page, request }) => {
  await createNote(request, 'Policy 12 June', 'Renewal details')
  await request.post('/api/tasks', { data: { text: 'Ring Sarah about the boiler' } })
  await page.goto('/tasks')
  await expect(page.getByRole('link', { name: '@Sarah', exact: true })).toBeVisible()

  const box = page.getByPlaceholder(/New task|Add/).first()
  await box.click()
  await box.pressSequentially('Add @sar')
  const list = page.getByRole('listbox', { name: 'People, notes and files' })
  await expect(list.getByRole('option', { name: /Sarah Example/ })).toBeVisible()
  await shot(page, 'task-typing')
  await page.keyboard.press('Enter')
  await expect(box).toHaveValue('Add @Sarah Example ')
  await expect(list).toBeHidden()
  await box.pressSequentially('to @pol')
  await list.getByRole('option', { name: /Policy 12 June/ }).click()
  await box.pressSequentially('tomorrow')
  await page.keyboard.press('Enter')
  await expect(box).toHaveValue('')

  const person = page.getByRole('link', { name: '@Sarah Example' })
  await expect(person).toBeVisible()
  await expect(page.getByRole('link', { name: '@Policy 12 June', exact: true })).toBeVisible()
  await shot(page, 'tasks')
  await person.click()
  await expect(page.getByRole('dialog', { name: 'Sarah Example' })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('link', { name: '@Policy 12 June', exact: true }).click()
  await expect(page.locator('.ProseMirror')).toContainText('Renewal details')
})

test('naming people, notes and files in a note', async ({ page, request }) => {
  await createNote(request, 'Boat plans', 'Two masts')
  const id = await createNote(request, 'Weekend', '')
  await page.route('**/api/mentions?q=budg*', (r) =>
    r.fulfill({
      json: [{ name: 'Budget.pdf', to: 'https://drive.google.com/file/d/f1/view', icon: '', kind: 'document', source: 'drive' }],
    }),
  )
  await page.goto(`/?item=${id}`)
  const body = await editor(page)
  await page.keyboard.type('With @sam')
  const option = (name: RegExp) => page.getByRole('option', { name })
  await expect(option(/Sam Reed/)).toBeVisible()
  await page.keyboard.press('Enter')
  await page.keyboard.type('see [[boat')
  await expect(option(/Boat plans/)).toBeVisible()
  await expect(option(/Sam Reed/)).toBeHidden()
  await page.keyboard.press('Tab')
  await page.keyboard.type('and @budg')
  await expect(option(/Budget\.pdf.*Google Drive/)).toBeVisible()
  await shot(page, 'note-typing')
  await option(/Budget/).click()
  await page.keyboard.type('today')
  await expect(body).toHaveText('With @Sam Reed see @Boat plans and @Budget.pdf today')
  await expect(body.locator('a')).toHaveCount(3)
  // Escape leaves the words as they are, and the note open.
  await page.keyboard.type(' @sa')
  await expect(option(/Sam Reed/)).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(option(/Sam Reed/)).toBeHidden()
  await page.keyboard.type('m')
  await expect(option(/Sam Reed/)).toBeHidden()
  await shot(page, 'note')

  await body.getByText('@Sam Reed').click()
  await expect(page.getByRole('dialog', { name: 'Sam Reed' })).toBeVisible()
  await page.keyboard.press('Escape')
  await body.getByText('@Boat plans').click()
  await expect(page.getByRole('dialog', { name: 'Note' }).locator('.ProseMirror')).toContainText('Two masts')
})

test.describe('on a phone', () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })
  test('the list stays on the screen, over what is being written in', async ({ page }) => {
    await page.goto('/tasks')
    const box = page.getByPlaceholder(/New task|Add/).first()
    await box.tap()
    await box.pressSequentially('Take the long way round to meet @')
    const list = page.getByRole('listbox')
    await expect(list).toBeVisible()
    const at = (await list.boundingBox())!
    expect(at.x).toBeGreaterThanOrEqual(0)
    expect(at.x + at.width).toBeLessThanOrEqual(390)
    await shot(page, 'phone')
    await list.getByRole('option', { name: /Sam Reed/ }).tap()
    await expect(box).toHaveValue('Take the long way round to meet @Sam Reed ')
    await expect(box).toBeFocused()
  })
})

test.describe('above a phone’s keyboard', () => {
  test.use({ viewport: { width: 394, height: 498 }, hasTouch: true, isMobile: true })
  test('the list opens level with the words, wherever they are', async ({ page, request }) => {
    for (const title of ['Plan one', 'Plan two', 'Plan three', 'Plan four']) await createNote(request, title, '')
    await page.goto(`/?item=${await createNote(request, 'Trip', '')}`)
    await editor(page)
    const list = page.getByRole('listbox')
    const row = list.getByRole('option').first()
    /** How far the middle of the first choice is from the middle of the line. */
    const off = async () => {
      await page.waitForTimeout(300) // the list has opened
      const line = await page.evaluate(() => {
        const { top, bottom } = getSelection()!.getRangeAt(0).getBoundingClientRect()
        return (top + bottom) / 2
      })
      const box = (await row.boundingBox())!
      return Math.abs(box.y + box.height / 2 - line)
    }
    const inside = async () => {
      const box = (await list.boundingBox())!
      expect(box.x).toBeGreaterThanOrEqual(0)
      expect(box.x + box.width).toBeLessThanOrEqual(394)
      expect(box.y).toBeGreaterThanOrEqual(0)
      expect(box.y + box.height).toBeLessThanOrEqual(498)
      return box
    }

    await page.keyboard.type('@')
    expect(await off()).toBeLessThan(2)
    await inside()
    await shot(page, 'place-top')
    // Further down, the list stays level and can be scrolled.
    await page.keyboard.press('Escape')
    await page.keyboard.press('Backspace')
    for (let i = 0; i < 3; i++) await page.keyboard.press('Enter')
    await page.keyboard.type('@')
    await expect(list).toBeVisible()
    await inside()
    await shot(page, 'place-middle')
    // At the very bottom it moves up as far as it must.
    await page.keyboard.press('Escape')
    await page.keyboard.press('Backspace')
    for (let i = 0; i < 12; i++) await page.keyboard.press('Enter')
    await page.waitForTimeout(300)
    await page.keyboard.type('@')
    await expect(list).toBeVisible()
    await inside()
    await shot(page, 'place-bottom')
    // Late in a line it goes over or under it, never on the words.
    await page.keyboard.press('Escape')
    await page.keyboard.press('Backspace')
    await page.keyboard.type('Ask about the boat and then @')
    await expect(list).toBeVisible()
    const box = await inside()
    await shot(page, 'place-late')
    const line = await page.evaluate(() => getSelection()!.getRangeAt(0).getBoundingClientRect().toJSON())
    expect(box.y >= line.bottom || box.y + box.height <= line.top).toBe(true)
  })
})

const WITH_SAM = 'With <a href="/contacts?contact=mail:sam@example.com">@Sam Reed</a>'

test('one backspace deletes a whole name', async ({ page, request }) => {
  await page.goto(`/?item=${await createNote(request, 'Sailing', WITH_SAM)}`)
  const body = await editor(page)
  await page.keyboard.press('Control+End')
  await page.keyboard.press('Backspace')
  await expect(body).toHaveText('With')
  await page.keyboard.type('Lee, too')
  await expect(body).toHaveText('With Lee, too')
  await expect(body.locator('a')).toHaveCount(0)

  await page.goto('/tasks')
  const box = page.getByPlaceholder(/New task|Add/).first()
  await box.click()
  await box.pressSequentially('Ring @sam')
  await expect(page.getByRole('option', { name: /Sam Reed/ })).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(box).toHaveValue('Ring @Sam Reed ')
  await page.keyboard.press('Backspace')
  await expect(box).toHaveValue('Ring @Sam Reed')
  await page.keyboard.press('Backspace')
  await expect(box).toHaveValue('Ring ')
  await page.keyboard.type('Lee')
  await page.keyboard.press('Enter')
  await expect(page.getByText('Ring Lee', { exact: true })).toBeVisible()

  // In a task that already names someone.
  await request.post('/api/tasks', { data: { text: 'Thank @Sam Reed' } })
  await page.reload()
  await page.getByText('Thank @Sam Reed').click({ position: { x: 5, y: 8 } })
  await page
    .getByRole('dialog')
    .getByRole('button', { name: 'Change the words' })
    .click({ position: { x: 3, y: 8 } })
  await page.keyboard.press('Backspace')
  await expect(page.getByRole('dialog').getByRole('textbox', { name: 'Task', exact: true })).toHaveValue('Thank ')
})

test('a plant is named in a note and a task, and opens from both', async ({ page, request }) => {
  await request.post('/api/plants', { multipart: { name: 'Rubber plant' } })
  await page.goto(`/?item=${await createNote(request, 'Windowsill', '')}`)
  const body = await editor(page)
  await page.keyboard.type('Turn @rubb')
  await expect(page.getByRole('option', { name: /Rubber plant.*Plant/ })).toBeVisible()
  await shot(page, 'plant')
  await page.keyboard.press('Enter')
  await expect(body.locator('a')).toHaveText('@Rubber plant')
  const plant = page.getByRole('dialog', { name: 'Rubber plant', exact: true })
  await body.locator('a').click()
  await expect(plant).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(plant).toBeHidden()
  await expect(body).toContainText('Turn @Rubber plant')

  await page.goto('/tasks')
  const box = page.getByPlaceholder(/New task|Add/).first()
  await box.pressSequentially('Repot @rubb')
  await expect(page.getByRole('option', { name: /Rubber plant/ })).toBeVisible()
  await page.keyboard.press('Enter')
  await page.keyboard.press('Enter')
  await page
    .locator('div')
    .filter({ hasText: /^Repot @Rubber plant$/ })
    .getByRole('link')
    .click()
  await expect(plant).toBeVisible()
  // It opens over the tasks, which are there again once it's closed.
  await expect(page).toHaveURL(/\/tasks\?/)
  await shot(page, 'plant-over-tasks')
  await page.keyboard.press('Escape')
  await expect(plant).toBeHidden()
  await expect(page).toHaveURL(/\/tasks$/)
  // Over an open task, Escape closes only the plant.
  await page.getByText('Repot @Rubber plant').click({ position: { x: 5, y: 8 } })
  const task = page.getByRole('dialog', { name: 'Repot @Rubber plant' })
  await task.getByRole('link', { name: '@Rubber plant' }).click()
  await expect(plant).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(plant).toBeHidden()
  await expect(task).toBeVisible()
})

test('a new name for a note reaches where it is named', async ({ page, request }) => {
  const id = await createNote(request, 'Old boat', 'Two masts')
  const other = await createNote(request, 'Log', `See <a href="/?item=${id}">@Old boat</a>, the old boat`)
  await request.post('/api/tasks', { data: { text: 'Paint @Old boat, my old boat' } })
  await page.goto('/tasks')
  await expect(page.getByRole('link', { name: '@Old boat' })).toBeVisible()
  await page.getByRole('link', { name: '@Old boat' }).click()
  await page.getByPlaceholder('Untitled').fill('New boat')
  await page.keyboard.press('Tab')
  await page.goBack()
  await expect(page.getByText('Paint @New boat, my old boat')).toBeVisible()
  await expect(page.getByRole('link', { name: '@New boat' })).toBeVisible()
  await page.goto(`/?item=${other}`)
  await expect(page.locator('.ProseMirror')).toHaveText('See @New boat, the old boat')
})

test.describe('with an Android keyboard', () => {
  // It sends no backspace key: it says what the word it is writing has become, or which text around the cursor went.
  const { defaultBrowserType: _, ...pixel } = devices['Pixel 7']
  test.use(pixel)
  const shorter = async (page: Page, from: number, to: number, word: string) => {
    const keyboard = await page.context().newCDPSession(page)
    const end = word.length
    await keyboard.send('Input.imeSetComposition', {
      text: word,
      selectionStart: end,
      selectionEnd: end,
      replacementStart: from,
      replacementEnd: to,
    })
  }

  test('one backspace deletes a whole name', async ({ page, request }) => {
    await page.goto(`/?item=${await createNote(request, 'Sailing again', WITH_SAM)}`)
    const body = await editor(page)
    await page.keyboard.press('Control+End')
    // "Reed" becomes "Ree".
    await shorter(page, 10, 14, 'Ree')
    await expect(body).toHaveText('With')
    await expect(body.locator('a')).toHaveCount(0)
    await page.keyboard.insertText('Lee')
    await expect(body).toHaveText('With Lee')
    await expect(body.locator('a')).toHaveCount(0)

    await page.goto('/tasks')
    const box = page.getByPlaceholder(/New task|Add/).first()
    await box.tap()
    await box.pressSequentially('Call @sam')
    await page.getByRole('option', { name: /Sam Reed/ }).tap()
    await page.keyboard.press('Backspace')
    await expect(box).toHaveValue('Call @Sam Reed')
    await shorter(page, 10, 14, 'Ree')
    await expect(box).toHaveValue('Call ')
    await page.keyboard.insertText('Lee')
    await expect(box).toHaveValue('Call Lee')
  })
})

for (const size of [
  { width: 390, height: 844 },
  { width: 1280, height: 860 },
])
  test(`a name on one of Home’s tasks opens straight away, ${size.width} wide`, async ({ page, request }) => {
    await page.setViewportSize(size)
    const plant = `Peace lily ${size.width}`
    const note = `Repotting ${size.width}`
    await request.post('/api/plants', { multipart: { name: plant } })
    await createNote(request, note, 'Fresh compost')
    const now = new Date()
    const due = [now.getFullYear(), now.getMonth() + 1, now.getDate()].map((n) => String(n).padStart(2, '0')).join('-')
    const made = await request.post('/api/tasks', { data: { text: `Move @${plant} using @${note} soon`, due, priority: 1 } })
    const { id } = await made.json()

    await page.goto('/')
    const name = page.getByRole('link', { name: `@${plant}`, exact: true })
    await expect(name).toBeVisible()
    await shot(page, `home-${size.width}`)
    await name.click()
    const card = page.getByRole('dialog', { name: plant, exact: true })
    await expect(card).toBeVisible()
    // Straight to the plant, with no task opened on the way.
    await expect(page).not.toHaveURL(/task=/)
    await shot(page, `home-plant-${size.width}`)
    await page.keyboard.press('Escape')
    await expect(card).toBeHidden()

    // A note opens over Home too, rather than leaving it.
    await page.getByRole('link', { name: `@${note}`, exact: true }).click()
    await expect(page.getByRole('dialog', { name: 'Note' }).locator('.ProseMirror')).toContainText('Fresh compost')
    await page.keyboard.press('Escape')
    await expect(page.getByRole('dialog', { name: 'Note' })).toBeHidden()

    // The words around the names still open the task.
    await page.getByRole('button', { name: new RegExp(`^Move @${plant}`) }).click({ position: { x: 6, y: 8 } })
    await expect(page).toHaveURL(new RegExp(`task=${id}`))
    await request.delete(`/api/tasks/${id}`)
  })

test('on a person’s card, a task’s other names open and their own opens the task', async ({ page, request }) => {
  const people = await (await request.get('/api/contacts')).json()
  const sam = people.find((p: { name: string }) => p.name === 'Sam Reed')
  const { id } = await (await request.post('/api/tasks', { data: { text: 'Bring @Sam Reed and @Sarah Example the ladder' } })).json()
  await page.goto(`/contacts?${new URLSearchParams({ contact: sam.id })}`)
  const card = page.getByRole('dialog', { name: 'Sam Reed' })
  const row = card.getByRole('listitem').filter({ hasText: 'the ladder' })
  await expect(row).toBeVisible()
  await shot(page, 'card')
  await row.getByRole('link', { name: '@Sarah Example', exact: true }).click()
  await expect(page.getByRole('dialog', { name: 'Sarah Example' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(row.getByRole('link', { name: '@Sam Reed', exact: true })).toHaveCount(0)
  const own = (await row.getByText('@Sam Reed', { exact: true }).boundingBox())!
  await page.mouse.click(own.x + own.width / 2, own.y + own.height / 2)
  await expect(page).toHaveURL(new RegExp(`task=${id}`))
  await request.delete(`/api/tasks/${id}`)
})
