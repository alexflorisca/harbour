import { expect, test, type Page } from '@playwright/test'
import { createNote, pretendSpeech } from './helpers'

/** Ask with a pretend AI and speech model. Returns the questions asked and whether each piece of the recording was sent
 * only to be written down. */
async function pretend(page: Page, words: string[]) {
  const asked: string[] = []
  const { planning } = await pretendSpeech(page, words, { ask: 'claude' })
  await page.route('**/api/ask', async (route) => {
    asked.push(route.request().postDataJSON().question)
    await route.fulfill({ status: 500, json: { detail: 'No AI here' } })
  })
  await page.goto('/ask')
  return { asked, planning }
}

const QUESTION = ['Where', 'did', 'I', 'leave', 'the', 'spare', 'key?']

test('speak a question, check the words, then ask it', async ({ page }) => {
  const { asked, planning } = await pretend(page, QUESTION)
  await page.getByPlaceholder('Ask a question…').fill('Quick one:')
  await page.getByRole('button', { name: 'Speak your question' }).click()
  // The words show while still speaking, after what was typed.
  await expect(page.getByText('Quick one: Where did')).toBeVisible()
  await page.getByRole('button', { name: 'Stop' }).click()
  const box = page.getByPlaceholder('Ask a question…')
  await expect(box).toHaveValue('Quick one: Where did I leave the spare key?')
  await expect(box).toBeFocused()
  expect(asked).toEqual([])
  expect(planning).not.toContain(true)
  await page.keyboard.press('Enter')
  await expect.poll(() => asked).toEqual(['Quick one: Where did I leave the spare key?'])
})

test('the send button asks a spoken question straight away', async ({ page }) => {
  const { asked } = await pretend(page, QUESTION)
  await page.getByRole('button', { name: 'Speak your question' }).click()
  await expect(page.getByText('Where did')).toBeVisible()
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect.poll(() => asked).toEqual(['Where did I leave the spare key?'])
  await expect(page.getByPlaceholder('Ask a follow-up…')).toHaveValue('')
})

test('Escape and silence leave what was typed', async ({ page }) => {
  const { asked } = await pretend(page, [])
  const box = page.getByPlaceholder('Ask a question…')
  await box.fill('Half typed')
  await page.getByRole('button', { name: 'Speak your question' }).click()
  await expect(page.getByRole('button', { name: 'Ask', exact: true })).toBeEnabled()
  await page.keyboard.press('Escape')
  await expect(box).toHaveValue('Half typed')

  await page.getByRole('button', { name: 'Speak your question' }).click()
  await expect(page.getByRole('button', { name: 'Ask', exact: true })).toBeEnabled()
  await page.waitForTimeout(400)
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.getByText('Didn’t catch that')).toBeVisible()
  await expect(box).toHaveValue('Half typed')
  expect(asked).toEqual([])
})

const ANA = {
  id: 'mail:ana.reyes-holt@example.com',
  name: 'Ana Reyes-Holt',
  given: 'Ana',
  family: 'Reyes-Holt',
  org: 'Harbour Homes',
  title: 'Property manager',
  phones: '07700 900123',
  emails: ['ana.reyes-holt@example.com'],
  photo: null,
  sent: 1,
  received: 2,
  last_at: null,
  page_id: null,
}

/** Ask answering with `answer` from these sources. */
async function answering(page: Page, answer: string, sources: object[], done: object) {
  await page.route('**/api/settings', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: { ...(await res.json()), ask: 'claude' } })
  })
  const events = { sources, text: answer, done }
  await page.route('**/api/ask', (route) =>
    route.fulfill({
      contentType: 'text/event-stream',
      body: Object.entries(events)
        .map(([type, data]) => `event: ${type}\ndata: ${JSON.stringify(data)}\n\n`)
        .join(''),
    }),
  )
  await page.route('**/api/contacts/person*', (route) => route.fulfill({ json: ANA }))
  await page.goto('/ask')
  await page.getByPlaceholder('Ask a question…').fill('Who manages the building?')
  await page.keyboard.press('Enter')
}

test('an answer opens the people it names and what it came from, and is still there after', async ({ page, request }) => {
  const id = await createNote(request, 'Letter from the managers', 'Ana Reyes-Holt is the new manager.')
  const source = {
    n: 1,
    id,
    title: 'Letter from the managers',
    kind: 'note',
    source: 'note',
    notebook: null,
    created_at: '2026-12-01T09:00:00Z',
  }
  await answering(
    page,
    'The new manager is **Ana Reyes-Holt** [1].\n\n- Write to ana.reyes-holt@example.com [1]',
    [source, { ...source, n: 2, id: '0'.repeat(32), title: 'Not used' }],
    { cited: [1], people: [{ ...ANA, said: 'Ana Reyes-Holt', reach: true }] },
  )

  const cards = page.getByRole('list', { name: 'Found in' }).getByRole('button')
  await expect(cards).toHaveCount(2)
  await cards.filter({ hasText: 'Property manager' }).click()
  const contact = page.getByRole('dialog', { name: 'Ana Reyes-Holt' })
  await expect(contact.getByRole('link', { name: '07700 900123' })).toHaveAttribute('href', /^tel:(0|\+44)7700900123$/)
  await page.goBack()
  await expect(contact).toBeHidden()

  // Her name in the answer opens the same.
  await page.getByRole('strong').getByRole('button', { name: 'Ana Reyes-Holt' }).click()
  await expect(contact).toBeVisible()
  await page.keyboard.press('Escape')

  await cards.filter({ hasText: 'Letter from the managers' }).click()
  const note = page.getByRole('dialog', { name: 'Note' })
  await expect(note.locator('.ProseMirror')).toContainText('Ana Reyes-Holt is the new manager.')
  await page.goBack()
  await expect(note).toBeHidden()
  await expect(cards).toHaveCount(2)
  await page.getByRole('button', { name: 'New chat' }).click()
  await expect(page.getByText('Ask anything')).toBeVisible()
})

test('an answer that cites nothing keeps what it looked at behind a line', async ({ page, request }) => {
  const id = await createNote(request, 'Boiler manual', 'How to bleed a radiator.')
  await answering(
    page,
    'I couldn’t find that.',
    [{ n: 1, id, title: 'Boiler manual', kind: 'note', source: 'note', notebook: null, created_at: '2026-12-01T09:00:00Z' }],
    { cited: [], people: [] },
  )
  const row = page.getByRole('button', { name: 'Boiler manual' })
  const lookedAt = page.getByRole('button', { name: 'Looked at 1 item' })
  // Once the answer is in: the row is on the page from then on, folded away.
  await expect(lookedAt).toBeVisible()
  await expect(row).not.toBeInViewport()
  await lookedAt.click()
  await row.click()
  await expect(page.getByRole('dialog', { name: 'Note' }).locator('.ProseMirror')).toContainText('How to bleed a radiator.')
})

test('something to add is checked and saved in the conversation, or answered after all', async ({ page, request }) => {
  await page.route('**/api/settings', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: { ...(await res.json()), ask: 'claude' } })
  })
  const answerOnly: boolean[] = []
  // What there is to add is worked out by the server for real, through Speak.
  await page.route('**/api/ask', async (route) => {
    const { question, answer_only } = route.request().postDataJSON()
    answerOnly.push(answer_only)
    const planned = await (await request.post('/api/voice/plan', { data: { text: question } })).json()
    const [type, data] = answer_only ? ['text', 'An answer.'] : ['actions', planned]
    await route.fulfill({
      contentType: 'text/event-stream',
      body: `event: ${type}\ndata: ${JSON.stringify(data)}\n\nevent: done\ndata: {"cited":[],"people":[]}\n\n`,
    })
  })
  await page.goto('/ask')
  const ask = async (words: string) => {
    await page.getByPlaceholder(/^Ask a/).fill(words)
    await page.keyboard.press('Enter')
  }
  await ask('remind me to descale the kettle on Friday')
  await expect(page.getByLabel('Edit')).toHaveValue('Descale the kettle')
  await page.getByRole('button', { name: 'Save', exact: true }).click()
  await expect(page.getByRole('main').getByText('Saved: 1 task')).toBeVisible()
  await expect(page.getByLabel('Edit')).toBeHidden()
  expect(JSON.stringify(await (await request.get('/api/tasks')).json())).toContain('Descale the kettle')

  await ask('make a note of the best walks')
  await page.getByRole('button', { name: 'Answer this as a question instead' }).click()
  await expect(page.getByText('An answer.')).toBeVisible()
  await expect(page.getByRole('heading', { name: 'make a note of the best walks' })).toHaveCount(1)
  expect(answerOnly).toEqual([false, false, true])
})
