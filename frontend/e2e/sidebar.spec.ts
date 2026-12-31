import { expect, test } from '@playwright/test'

test.use({ viewport: { width: 1280, height: 1000 } })
test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('sidebar', 'expanded'))
})
test.afterEach(async ({ request }) => {
  await request.put('/api/settings/sidebar', { data: {} })
})

test('Daily and Life hold the pages, and stay as they were left unless Settings says otherwise', async ({ page }) => {
  await page.goto('/home')
  const sidebar = page.getByRole('complementary')
  const folder = (name: string) => sidebar.getByRole('button', { name: new RegExp(`^${name}`) })
  const contacts = sidebar.getByRole('button', { name: 'Contacts', exact: true })
  const journal = sidebar.getByRole('button', { name: 'Journal', exact: true })
  await expect(folder('Daily')).toBeVisible()
  await expect(contacts).not.toBeInViewport()
  await folder('Daily').click()
  await expect(contacts).toBeInViewport()
  await page.reload()
  await expect(contacts).toBeInViewport()
  await expect(journal).not.toBeInViewport()

  await page.goto('/settings?tab=appearance#sidebar')
  await page.getByRole('switch', { name: 'Keep folders open' }).click()
  await folder('Life').click()
  await expect(journal).toBeInViewport()
  await page.reload()
  await expect(folder('Life')).toBeVisible()
  await expect(journal).not.toBeInViewport()
  await expect(contacts).not.toBeInViewport()
})

test('pages are reordered in their folder, moved to the other, put on their own and hidden', async ({ page }) => {
  await page.goto('/settings?tab=appearance#sidebar')
  const sidebar = page.getByRole('complementary')
  await sidebar.getByRole('button', { name: /^Daily/ }).click()
  const names = sidebar.getByRole('button', { name: /^(Home|Daily|Tasks|Email|Calendar|Contacts|Habits|Life)( \d+)?$/ })
  await expect(names).toHaveText([/Home/, /Daily/, /Tasks/, /Email/, /Calendar/, /Contacts/, /Life/, /Habits/])
  await page.getByRole('button', { name: 'Move Calendar up' }).click()
  await expect(names).toHaveText([/Home/, /Daily/, /Tasks/, /Calendar/, /Email/, /Contacts/, /Life/, /Habits/])

  const put = async (label: string, where: string) => {
    await page.getByRole('button', { name: `Where ${label} shows` }).click()
    await page.getByRole('menu').getByText(where, { exact: true }).click()
  }
  await put('Habits', 'In Daily')
  await expect(names).toHaveText([/Home/, /Daily/, /Tasks/, /Calendar/, /Email/, /Contacts/, /Habits/, /Life/])
  await put('Tasks', 'On its own')
  await expect(names).toHaveText([/Home/, /Daily/, /Calendar/, /Email/, /Contacts/, /Habits/, /Tasks/, /Life/])
  await put('Contacts', 'Hidden')
  await page.getByRole('button', { name: 'Move Tasks up' }).click()
  await expect(names).toHaveText([/Home/, /Tasks/, /Daily/, /Calendar/, /Email/, /Habits/, /Life/])
  await page.reload()
  await expect(names).toHaveText([/Home/, /Tasks/, /Daily/, /Calendar/, /Email/, /Habits/, /Life/])
})

test('a row dragged in the sidebar goes where it is let go, into and out of folders', async ({ page }) => {
  await page.goto('/home')
  const sidebar = page.getByRole('complementary')
  const row = (name: string) => sidebar.getByRole('button', { name: new RegExp(`^${name}( \\d+)?$`) })
  await row('Daily').click()
  const names = sidebar.getByRole('button', { name: /^(Home|Daily|Tasks|Email|Calendar|Contacts|Habits|Life)( \d+)?$/ })
  await expect(row('Contacts')).toBeInViewport()
  await page.waitForTimeout(600)
  /** Drags a row to a part of another: 0 is its top, 1 its bottom. */
  const drag = async (name: string, to: string, part: number, wait = 0) => {
    const from = (await row(name).boundingBox())!
    await page.mouse.move(from.x + 40, from.y + from.height / 2)
    await page.mouse.down()
    await page.mouse.move(from.x + 40, from.y + from.height / 2 + 12, { steps: 3 })
    const over = (await row(to).boundingBox())!
    await page.mouse.move(over.x + 60, over.y + over.height * part, { steps: 5 })
    await page.waitForTimeout(100 + wait)
    if (!wait) await expect(page.locator('[data-drop-line]')).toBeVisible()
  }
  await drag('Contacts', 'Tasks', 0.2)
  await page.mouse.up()
  await expect(names).toHaveText([/Home/, /Daily/, /Contacts/, /Tasks/, /Email/, /Calendar/, /Life/, /Habits/])
  await expect(page).toHaveURL(/home/)

  // Out of the folder, then a folder itself, then into one that opens when it's held over it.
  await drag('Email', 'Home', 0.2)
  await page.mouse.up()
  await expect(names).toHaveText([/Email/, /Home/, /Daily/, /Contacts/, /Tasks/, /Calendar/, /Life/, /Habits/])
  await drag('Life', 'Daily', 0.2)
  await page.mouse.up()
  await expect(names).toHaveText([/Email/, /Home/, /Life/, /Habits/, /Daily/, /Contacts/, /Tasks/, /Calendar/])
  await drag('Email', 'Life', 0.6, 1300)
  await expect(row('Habits')).toBeInViewport()
  const habits = (await row('Habits').boundingBox())!
  await page.mouse.move(habits.x + 60, habits.y + 3, { steps: 4 })
  await page.waitForTimeout(100)
  await page.mouse.up()
  await expect(names).toHaveText([/Home/, /Life/, /Email/, /Habits/, /Daily/, /Contacts/, /Tasks/, /Calendar/])

  // Escape puts it back, and a plain click still opens the page.
  await drag('Tasks', 'Home', 0.2)
  await page.keyboard.press('Escape')
  await page.mouse.up()
  await expect(page.locator('[data-drop-line]')).toHaveCount(0)
  await expect(names).toHaveText([/Home/, /Life/, /Email/, /Habits/, /Daily/, /Contacts/, /Tasks/, /Calendar/])
  await page.reload()
  await expect(names).toHaveText([/Home/, /Life/, /Email/, /Habits/, /Daily/, /Contacts/, /Tasks/, /Calendar/])
  await row('Tasks').click()
  await expect(page).toHaveURL(/tasks/)
})

test('on a phone a row is held, then dragged', async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })
  const page = await context.newPage()
  await page.goto('/home')
  await page.getByRole('button', { name: 'Open menu' }).tap()
  const sidebar = page.getByRole('complementary')
  const names = sidebar.getByRole('button', { name: /^(Home|Pinned|Library)$/ })
  await expect(names).toHaveText([/Home/, /Pinned/, /Library/])
  await page.waitForTimeout(600)
  const middle = async (name: string) => {
    const box = (await sidebar.getByRole('button', { name, exact: true }).boundingBox())!
    return { x: box.x + 60, y: box.y + box.height / 2 }
  }
  const finger = await context.newCDPSession(page)
  const touch = (type: 'touchStart' | 'touchMove' | 'touchEnd', at?: { x: number; y: number }) =>
    finger.send('Input.dispatchTouchEvent', { type, touchPoints: at ? [at] : [] })
  const from = await middle('Library')
  const to = await middle('Pinned')
  await touch('touchStart', from)
  await page.waitForTimeout(450)
  for (const y of [from.y - 10, (from.y + to.y) / 2, to.y - 10]) await touch('touchMove', { x: from.x, y })
  await expect(page.locator('[data-drop-line]')).toBeVisible()
  await touch('touchEnd')
  await expect(names).toHaveText([/Home/, /Library/, /Pinned/])
  await context.close()
})
