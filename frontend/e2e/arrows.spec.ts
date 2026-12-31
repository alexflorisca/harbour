import { expect, test, type Page } from '@playwright/test'
import { addDays, format } from 'date-fns'

// Every page, sheet and picker is moved through with the arrows.

const press = async (page: Page, ...keys: string[]) => {
  for (const key of keys) await page.keyboard.press(key)
}
const focused = (page: Page) => page.locator(':focus')

test('a grid of pictures goes the way it looks', async ({ page, request }) => {
  for (const name of ['Aft', 'Bow', 'Cleat', 'Deck', 'Ensign', 'Fender']) await request.post('/api/notebooks', { data: { name } })
  await page.setViewportSize({ width: 1000, height: 900 })
  await page.goto('/notebooks')
  const cards = page.locator('main [data-row]:visible')
  await expect(cards.first()).toBeVisible()
  await expect.poll(() => cards.count()).toBeGreaterThan(5)
  const box = async () => (await focused(page).boundingBox())!

  await press(page, 'ArrowDown')
  await expect(cards.first()).toBeFocused()
  const first = await box()
  await press(page, 'ArrowRight')
  const right = await box()
  expect(right.y).toBeCloseTo(first.y, -1)
  expect(right.x).toBeGreaterThan(first.x)
  await press(page, 'ArrowDown')
  const below = await box()
  expect(below.x).toBeCloseTo(right.x, -1)
  expect(below.y).toBeGreaterThan(right.y)
  await press(page, 'ArrowUp', 'ArrowLeft')
  await expect(cards.first()).toBeFocused()
})

test('notes shown as pictures are moved through before one is opened, and from the search box', async ({ page, request }) => {
  for (const title of ['Rigging', 'Rowlock']) await request.post('/api/items', { data: { title, body_html: '<p>Notes on it</p>' } })
  await page.goto('/?view=notes')
  await page.getByRole('button', { name: 'Show as icons' }).click()
  const tiles = page.locator('[data-page] [data-row]')
  await expect(tiles.first()).toBeVisible()
  await press(page, 'ArrowDown')
  await expect(tiles.first()).toBeFocused()
  await expect(page).not.toHaveURL(/item=/)
  await press(page, 'ArrowUp')
  await expect(page.getByPlaceholder(/^Search/)).toBeFocused()
  await press(page, 'ArrowDown', 'Enter')
  await expect(page).toHaveURL(/item=/)
  await page.goto('/?view=notes')
  await page.getByRole('button', { name: 'Show as a list' }).click()
})

test('a day’s name in the calendar never covers the row the arrows are on', async ({ page, request }) => {
  const day = (n: number) => format(addDays(new Date(), n), 'yyyy-MM-dd')
  const made: string[] = []
  for (let n = 1; n < 13; n++) {
    const task = await request.post('/api/tasks', { data: { text: `Coil rope ${n}`, due: day(1 + (n % 3)), list: 'ropes' } })
    made.push((await task.json()).id)
  }
  await page.setViewportSize({ width: 1000, height: 520 })
  await page.goto('/calendar')
  await expect(page.getByText('Coil rope 12')).toBeVisible()
  /** How far the row is clear of the heading above it, which has to fit the line around it (6 px). */
  const clear = () =>
    page.evaluate(() => {
      const row = document.activeElement!
      // A day's name is stopped at too, and what is above the list.
      if (row.closest('h2') || !row.closest('section')) return Infinity
      const heading = row.closest('section')!.querySelector('h2')!.parentElement!
      return row.getBoundingClientRect().top - heading.getBoundingClientRect().bottom
    })
  // From a day's name ↓ goes to the first task's name, never its tick, where Enter would do something else.
  await page
    .getByRole('heading', { name: /Tomorrow/ })
    .getByRole('button')
    .focus()
  await press(page, 'ArrowDown')
  await expect(focused(page)).toHaveAttribute('data-row')
  await page.locator('body').evaluate(() => (document.activeElement as HTMLElement).blur())

  for (const key of ['ArrowDown', 'ArrowUp']) {
    for (let n = 0; n < 12; n++) {
      await press(page, key)
      expect(await clear()).toBeGreaterThanOrEqual(6)
    }
    if (process.env.SHOTS) await page.screenshot({ path: `${process.env.SHOTS}/calendar-${key}.png` })
  }
  for (const id of made) await request.delete(`/api/tasks/${id}`)
})

test('tabs go along by ← and →', async ({ page }) => {
  await page.goto('/settings')
  const tab = (name: string) => page.getByRole('tab', { name })
  await tab('Appearance').focus()
  await press(page, 'ArrowRight')
  await expect(tab('Keyboard')).toBeFocused()
  await expect(tab('Keyboard')).toHaveAttribute('aria-selected', 'true')
  await press(page, 'ArrowLeft')
  await expect(tab('Appearance')).toHaveAttribute('aria-selected', 'true')
})

test('a day is chosen with the arrows, and the focus goes back to what opened the picker', async ({ page, request }) => {
  await request.post('/api/tasks', { data: { text: 'Grease winch', due: '2031-03-12', list: 'arrows' } })
  await page.goto('/tasks?list=arrows')
  const due = page.locator('main').getByRole('button', { name: /12 Mar/ })
  await due.click()
  await press(page, 'ArrowDown')
  await expect(focused(page)).toHaveAttribute('data-day', '2031-03-12')
  await press(page, 'ArrowDown', 'ArrowRight')
  await expect(focused(page)).toHaveAttribute('data-day', '2031-03-20')
  await press(page, 'PageDown')
  await expect(focused(page)).toHaveAttribute('data-day', '2031-04-20')
  await press(page, 'Escape')
  await expect(due).toBeFocused()
})

test('a picker opens on its search, ↓ goes into the list, and closing it goes back', async ({ page, request }) => {
  for (const title of ['Bean stew', 'Lemon tart'])
    await request.post('/api/items', { data: { title, body_html: '<p>Stir</p>', tags: ['recipe'] } })
  await page.goto('/meals')
  const days = page.locator('main [data-row]:visible')
  await expect(days.first()).toBeVisible()
  await press(page, 'ArrowDown', 'Enter')
  const box = page.getByPlaceholder('Find a recipe')
  await expect(box).toBeFocused()
  const recipes = page.getByRole('dialog').locator('[data-row]')
  await expect(recipes).toHaveCount(2)
  await press(page, 'ArrowDown')
  await expect(recipes.first()).toBeFocused()
  await press(page, 'ArrowUp')
  await expect(box).toBeFocused()
  await press(page, 'Escape')
  await expect(days.first()).toBeFocused()
})

test('the arrows go to whatever is nearest: a row, its buttons, a box, the sidebar and back', async ({ page, request }) => {
  for (const text of ['Wax the oars', 'Splice the rope'])
    await request.post('/api/tasks', { data: { text, due: '2031-03-12', list: 'boats' } })
  await page.goto('/tasks?list=boats')
  const row = (name: string) => page.locator('main [data-row]:visible', { hasText: name })
  await expect(row('Splice the rope')).toBeVisible()
  const main = page.locator('main:visible')
  const focused = page.locator(':focus')

  // → goes through a row's buttons and ← comes back; ↓ goes by them.
  await page.keyboard.press('ArrowDown')
  const first = await focused.innerText()
  await page.keyboard.press('ArrowRight')
  await expect(focused).not.toHaveAttribute('data-row')
  await expect(main.locator(':focus')).toHaveCount(1)
  await page.keyboard.press('ArrowLeft')
  await expect(focused).toHaveText(first, { useInnerText: true })
  await page.keyboard.press('ArrowDown')
  await expect(focused).toHaveAttribute('data-row')
  await expect(focused).not.toHaveText(first, { useInnerText: true })

  // ← goes on to the sidebar, at the page that's open, and → comes back.
  const here = page.locator('aside').getByRole('button', { name: 'Tasks', exact: true })
  for (let i = 0; i < 4 && !(await here.evaluateAll((all) => all.includes(document.activeElement as HTMLElement))); i++)
    await page.keyboard.press('ArrowLeft')
  await expect(here).toBeFocused()
  await page.keyboard.press('ArrowRight')
  await expect(main.locator(':focus')).toHaveCount(1)

  // In a box they move the cursor, and leave from its ends.
  const box = main.getByRole('textbox').first()
  await box.fill('oars')
  await page.keyboard.press('ArrowLeft')
  await expect(box).toBeFocused()
  await page.keyboard.press('ArrowRight')
  await expect(box).toBeFocused()
  await page.keyboard.press('ArrowRight')
  await expect(box).not.toBeFocused()
})

test('↓ and ↑ go through everything in the sidebar, one after another', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('sidebar', 'expanded'))
  await page.setViewportSize({ width: 1280, height: 1100 })
  await page.goto('/home')
  const side = page.locator('aside:visible')
  const button = (name: string) => side.getByRole('button', { name, exact: true })
  // A folder opened with the mouse is gone on from.
  await expect(button('Life')).toHaveAttribute('aria-expanded', 'false')
  await button('Life').click()
  await press(page, 'ArrowDown')
  await expect(side.locator(':focus')).toHaveCount(1)
  await expect(button('Life')).not.toBeFocused()

  await button('New note').focus()
  const names = async (key: string, last: string) => {
    const all: string[] = []
    while (all.length < 40 && all.at(-1) !== last) {
      await press(page, key)
      all.push(await side.locator(':focus').evaluate((el: HTMLElement) => (el.ariaLabel || el.innerText).split('\n')[0].trim()))
    }
    return all
  }
  const down = await names('ArrowDown', 'Settings')
  expect(down.slice(0, 2)).toEqual(['Search', 'Home'])
  for (const name of ['Life', 'Plants', 'Library', 'Trash']) expect(down.filter((n) => n === name)).toHaveLength(1)
  expect(down.indexOf('Plants')).toBeGreaterThan(down.indexOf('Life'))
  expect(await names('ArrowUp', 'New note')).toEqual([...down.slice(0, -1).reverse(), 'New note'])
})
