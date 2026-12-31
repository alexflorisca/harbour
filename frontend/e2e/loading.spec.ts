import { expect, test } from '@playwright/test'

// A page that can't load must not look like an empty one.

test.use({ viewport: { width: 393, height: 851 }, hasTouch: true, isMobile: true })

for (const [name, path, api] of [
  ['tasks', '/tasks', '**/api/tasks*'],
  ['habits', '/habits', '**/api/habits*'],
  ['contacts', '/contacts', '**/api/contacts*'],
])
  test(`${name} that can’t be loaded say so, and load on Try again`, async ({ page }) => {
    await page.route(api, (r) => r.fulfill({ status: 500, json: { detail: 'Internal error' } }))
    await page.goto(path)
    const notice = page.getByRole('main').getByRole('alert')
    await expect(notice).toContainText(`Couldn’t load your ${name}.`)
    await expect(notice).not.toContainText('Internal error')
    await page.unroute(api)
    await notice.getByRole('button', { name: 'Try again' }).tap()
    await expect(notice).toHaveCount(0)
  })

test('a note that can’t be loaded still has a way back', async ({ page, request }) => {
  const { id } = await (await request.post('/api/items', { data: { title: 'Tide tables', body_html: '<p>High at six</p>' } })).json()
  await page.route(`**/api/items/${id}`, (r) => r.fulfill({ status: 500, json: {} }))
  await page.goto(`/?item=${id}`)
  await expect(page.getByText('Couldn’t load this.')).toBeVisible()
  await page.getByRole('main').getByRole('button', { name: 'Back', exact: true }).tap()
  await expect(page).not.toHaveURL(/item=/)
})

test('icons grow with the text, once', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('text-size', 'largest'))
  await page.goto('/tasks')
  const wide = (name: string) => page.getByRole('main').getByRole('button', { name }).locator('svg').evaluate((e) => e.getBoundingClientRect().width)
  await expect(page.getByRole('main').getByRole('button', { name: 'Search' })).toBeVisible()
  expect(Math.abs((await wide('Search')) - 27.5)).toBeLessThan(1)
})
