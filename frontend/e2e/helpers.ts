import { expect, type APIRequestContext, type Locator, type Page } from '@playwright/test'

export async function createNote(request: APIRequestContext, title: string, body: string): Promise<string> {
  const r = await request.post('/api/items', { data: { title, body_html: `<p>${body}</p>` } })
  expect(r.ok()).toBeTruthy()
  return (await r.json()).id
}

/** Picks from one of the app's own drop-downs. */
export async function choose(page: Page, button: Locator, option: string) {
  await button.click()
  await page.getByRole('menuitemradio', { name: option, exact: true }).click()
}

/** A new note, from the narrow sidebar's menu. */
export async function startNote(page: Page) {
  await page.getByRole('complementary').getByRole('button', { name: 'New', exact: true }).click()
  await page.getByRole('menuitem', { name: /^Note/ }).click()
}

/** The open note's text, with the cursor in it. */
export async function editor(page: Page) {
  const body = page.locator('.ProseMirror')
  await body.click()
  return body
}

/** A pretend speech model: each piece of the recording gives one more word of `words`, and the last gives them all.
 * Returns whether each piece was sent to find tasks in, rather than only to be written down. */
export async function pretendSpeech(page: Page, words: string[], settings = {}) {
  const planning: boolean[] = []
  let pieces = 0
  let received = 0
  await page.route('**/api/settings', async (route) => {
    const res = await route.fetch()
    await route.fulfill({ json: { ...(await res.json()), ...settings, transcription: true } })
  })
  await page.route('**/api/voice/warm*', (route) => route.fulfill({ status: 204 }))
  await page.route('**/api/voice/listen', async (route) => {
    const body = route.request().postDataBuffer()!.toString('latin1')
    planning.push(!/name="planning"\r\n\r\nfalse/.test(body))
    const final = /name="final"\r\n\r\ntrue/.test(body)
    received += 1
    const text = words.slice(0, final ? undefined : Math.min(++pieces, words.length - 1)).join(' ')
    await route.fulfill({ json: { text, actions: [], planning: false, received } })
  })
  return { planning }
}
