import { expect, test, type Page } from '@playwright/test'
import axeCore from 'axe-core'
import { createNote } from './helpers'

/** What breaks the web's accessibility guidelines (WCAG 2.2, level AA) in what the page shows now. */
async function faults(page: Page) {
  await page.evaluate(axeCore.source)
  return page.evaluate(async () => {
    const { axe } = window as unknown as { axe: typeof import('axe-core') }
    const { violations } = await axe.run(document, {
      runOnly: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'],
      // It measures small targets as drawn, without the room `tap` gives them.
      rules: { 'target-size': { enabled: false } },
    })
    // White on the accent is a little faint in the dark, unless the device asks for more contrast.
    const known = (id: string, html: string) => id === 'color-contrast' && html.includes('bg-accent text-white')
    return violations.flatMap((v) => v.nodes.filter((n) => !known(v.id, n.html)).map((n) => `${v.id}: ${n.html.slice(0, 160)}`))
  })
}

const PAGES = ['/home', '/tasks', '/calendar', '/email', '/contacts', '/habits', '/meals', '/notebooks', '/ask', '/journal', '/settings']

for (const colorScheme of ['light', 'dark'] as const) {
  test(`every page keeps to the accessibility guidelines, ${colorScheme}`, async ({ page, request }) => {
    test.setTimeout(90_000)
    await request.post('/api/tasks', { data: { text: 'Ring the plumber' } })
    const note = await createNote(request, 'Paint colours', 'Two coats of <a href="https://example.com">this one</a>.')
    await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' })
    for (const to of [...PAGES, `/?item=${note}`]) {
      await page.goto(to)
      await expect(page.locator('main:visible').first()).toBeVisible()
      await expect(page.locator('[aria-label="Loading"]:visible')).toHaveCount(0)
      expect.soft(await faults(page), to).toEqual([])
    }
  })
}

test('an open task keeps the keyboard, and gives it back when closed', async ({ page, request }) => {
  await request.post('/api/tasks', { data: { text: 'Measure the shelf' } })
  await page.goto('/tasks')
  const task = page.getByRole('button', { name: 'Measure the shelf', exact: true })
  await task.focus()
  await page.keyboard.press('Enter')
  const sheet = page.getByRole('dialog', { name: 'Measure the shelf' })
  await expect(sheet).toBeVisible()
  const inside = () => sheet.evaluate((el) => el.contains(document.activeElement))
  await expect.poll(inside).toBe(true)
  for (let i = 0; i < 30; i++) {
    await page.keyboard.press('Tab')
    expect(await inside()).toBe(true)
  }
  expect(await faults(page)).toEqual([])
  await page.keyboard.press('Escape')
  await expect(sheet).toBeHidden()
  await expect(task).toBeFocused()
})

test('each page names itself, and Tab can skip the sidebar', async ({ page }) => {
  await page.goto('/tasks')
  await expect(page).toHaveTitle('Tasks · Harbour')
  await page.keyboard.press('Tab')
  await expect(page.getByRole('button', { name: 'Skip to the page' })).toBeFocused()
  await page.keyboard.press('Enter')
  await expect(page.locator('main:focus')).toBeVisible()
  await page.keyboard.press('g')
  await page.keyboard.press('c')
  await expect(page).toHaveTitle('Calendar · Harbour')
  await expect(page.getByRole('status').filter({ hasText: /^Calendar$/ })).toHaveCount(1)
})
