import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

const made = async (request: APIRequestContext, tag: string) =>
  (await (await request.get('/api/items', { params: { tag } })).json()).items as { title: string }[]

async function newRecipe(page: Page) {
  await page.goto('/home')
  await page.getByRole('button', { name: 'New', exact: true }).click()
  await page.getByRole('menuitem', { name: 'New recipe' }).click()
  await expect(page.getByLabel('Title', { exact: true })).toHaveValue('New recipe')
}

/** Goes to another page without a reload, as a link in the app does. */
const goHome = (page: Page) => page.getByRole('complementary').getByRole('button', { name: 'Home', exact: true }).click()

test('a recipe left blank is deleted, and one with an ingredient is kept', async ({ page, request }) => {
  await newRecipe(page)
  expect(await made(request, 'recipe')).toHaveLength(1)
  await goHome(page)
  await expect.poll(() => made(request, 'recipe')).toHaveLength(0)

  await newRecipe(page)
  await page.locator('.ProseMirror ul li').first().click()
  await page.keyboard.type('2 eggs')
  const discards: string[] = []
  page.on('request', (r) => r.url().endsWith('/discard-if-empty') && discards.push(r.url()))
  await goHome(page)
  await page.waitForTimeout(1500)
  expect(await made(request, 'recipe')).toHaveLength(1)
  expect(discards).toEqual([])
})

test('a receipt left blank is deleted, and one left mid-field keeps what was typed', async ({ page, request }) => {
  const start = async () => {
    const receipt = await (await request.post('/api/receipts')).json()
    await page.goto(`/?item=${receipt.id}`)
    await expect(page.getByLabel('Shop', { exact: true })).toBeVisible()
  }
  await start()
  await goHome(page)
  await expect.poll(() => made(request, 'receipt')).toHaveLength(0)

  await start()
  await page.getByLabel('Shop', { exact: true }).fill('Corner Shop')
  // Back leaves the page with the field still focused.
  await page.evaluate(() => {
    history.pushState({}, '', '/home')
    dispatchEvent(new PopStateEvent('popstate', { state: {} }))
  })
  await expect.poll(async () => (await made(request, 'receipt')).map((r) => r.title)).toEqual(['Corner Shop'])
  await page.waitForTimeout(1000)
  expect(await made(request, 'receipt')).toHaveLength(1)
})
