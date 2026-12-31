import { expect, test } from '@playwright/test'
import type { Task } from '../src/api'

// Tasks that ask because of an email, and ones waiting for someone. What the emails led to is pretended; the rest is real.

test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

const LINK = 'https://mail.google.com/mail/u/0/#all/18c1f0a2b3c4d5e6'

test('a task asks, steps aside for a reply, and comes back', async ({ page, request }) => {
  const add = async (text: string) => (await (await request.post('/api/tasks', { data: { text } })).json()).id as string
  const cover = await add('Add Robin to the Northwind cover')
  const quote = await add('Get the boiler quote from Odile')
  await add('Choose paint for the hall')
  const asks: Record<string, Task['asks']> = {
    [cover]: { kind: 'looks_done', who: 'Northwind', link: LINK, subject: 'Your cover has changed' },
    [quote]: { kind: 'wait', who: 'Odile', link: LINK, subject: 'Boiler' },
  }
  await page.route(/\/api\/tasks(\?(?!done=true).*)?$/, async (route) => {
    if (route.request().method() !== 'GET') return route.continue()
    const tasks: Task[] = await (await route.fetch()).json()
    await route.fulfill({ json: tasks.map((t) => (asks[t.id] ? { ...t, asks: asks[t.id] } : t)) })
  })
  await page.route(/\/api\/tasks\/\w+$/, async (route) => {
    // Answering it, either way, is the end of the question.
    delete asks[route.request().url().split('/').pop()!]
    await route.continue()
  })

  await page.goto('/tasks')
  await expect(page.getByRole('heading', { level: 2 }).first()).toHaveText('Worth a look')
  await expect(page.getByText('Looks done: Your cover has changed')).toBeVisible()
  await expect(page.getByText('You emailed Odile. Wait for their reply?')).toBeVisible()
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/asks.png` })

  await page.getByRole('button', { name: 'Wait', exact: true }).tap()
  await expect(page.getByText(/^Comes back on \w+day/)).toBeVisible()
  await expect(page.getByText('Get the boiler quote from Odile')).toBeHidden()

  await page.getByRole('button', { name: 'Tick it off' }).tap()
  await expect(page.getByText('Done: Add Robin to the Northwind cover')).toBeVisible()
  await expect(page.getByText('Worth a look')).toBeHidden()

  await page.getByRole('button', { name: /^Waiting for someone/ }).last().tap()
  await expect(page.getByText('Get the boiler quote from Odile')).toBeVisible()
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/waiting.png` })
  const back = page.getByRole('button', { name: /, back on \w+day$/ })
  await back.tap()
  if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/menu.png` })
  await page.getByRole('menuitem', { name: 'Bring it back now' }).tap()
  await expect(page.getByText('Back on your list')).toBeVisible()
  await expect(back).toBeHidden()

  // Any task can be set aside by hand.
  await page.getByRole('button', { name: 'Choose paint for the hall' }).tap()
  const sheet = page.getByRole('dialog')
  await sheet.getByRole('button', { name: 'Waiting for someone' }).tap()
  await page.getByRole('menuitem', { name: /^In a week/ }).tap()
  await expect(sheet.getByRole('button', { name: /^Waiting, back on \d+ \w+$/ })).toBeVisible()
})
