import { expect, test } from '@playwright/test'

test.use({ viewport: { width: 1280, height: 860 } })

test('going between lists shows each at once, without asking the server or moving the lists', async ({ page, request }) => {
  const today = new Date().toLocaleDateString('sv')
  const add = async (data: object) => (await (await request.post('/api/tasks', { data })).json()).id
  const made: string[] = []
  for (let i = 0; i < 40; i++) made.push(await add({ text: `sand plank ${i}`, list: 'Boat', due: today }))
  made.push(await add({ text: 'oil the gate', list: 'Garden' }))

  await page.goto('/tasks')
  const main = page.locator('main', { has: page.getByPlaceholder(/^New task/) })
  const list = (name: string) => main.getByRole('button', { name: new RegExp(`^${name}`) })
  const task = (text: string) => main.getByRole('button', { name: text, exact: true })
  await expect(task('oil the gate')).toBeAttached()
  const before = (await list('Garden').boundingBox())!.y
  const box = page.getByPlaceholder(/^New task/)
  const boxBefore = (await box.boundingBox())!.y

  // From here on nothing more comes from the server.
  await page.waitForLoadState('networkidle')
  const asked: string[] = []
  await page.route('**/api/tasks*', (route) => void asked.push(route.request().url()))

  await list('Garden').click()
  await expect(page).toHaveURL(/list=Garden/)
  await expect(task('sand plank 0')).toHaveCount(0)
  await expect(task('oil the gate')).toBeVisible()
  await expect(list('Garden')).toHaveAttribute('aria-pressed', 'true')
  expect((await list('Garden').boundingBox())!.y).toBe(before)
  // The picture stays, though nothing here is for today, so what is under it does too.
  await expect(main.getByText('Nothing for today.')).toBeVisible()
  expect((await box.boundingBox())!.y).toBe(boxBefore)

  await list('Boat').click()
  await expect(main.getByRole('button', { name: /^sand plank/ })).toHaveCount(40)
  await expect(task('oil the gate')).toHaveCount(0)
  // Back is the list before, and the pill goes with it.
  await page.goBack()
  await expect(list('Garden')).toHaveAttribute('aria-pressed', 'true')
  await expect(list('Boat')).toHaveAttribute('aria-pressed', 'false')
  await expect(task('oil the gate')).toBeVisible()
  await list('All').click()
  await expect(main.getByRole('button', { name: /^sand plank/ })).toHaveCount(40)
  // Without its own list asked for, whatever else the page looks at again.
  expect(asked.filter((url) => url.includes('list='))).toEqual([])

  for (const id of made) await request.delete(`/api/tasks/${id}`)
})
