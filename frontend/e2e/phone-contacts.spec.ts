import { expect, test, type Page } from '@playwright/test'

interface Someone {
  id: string
  name: string
  given?: string
  family?: string
  phones: string[]
  emails: string[]
}

/** The page as the Android app opens it, with these contacts on the phone and Android's question answered `answer`. */
async function onPhone(page: Page, people: Someone[], answer: 'granted' | 'denied' = 'granted') {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.addInitScript(
    ([people, answer]) => {
      const w = window as unknown as Record<string, unknown>
      let allowed = sessionStorage.getItem('allowed') ?? 'prompt'
      const replies: Record<string, () => unknown> = {
        device: () => ({ id: 'abcdef0123456789', name: 'My phone' }),
        read: () => ({ people }),
        checkPermissions: () => ({ contacts: allowed }),
        requestPermissions: () => {
          sessionStorage.setItem('allowed', (allowed = answer))
          return { contacts: allowed }
        },
        openSettings: () => undefined,
      }
      w.androidBridge = { postMessage: () => {} }
      w.Capacitor = {
        PluginHeaders: [{ name: 'PhoneContacts', methods: Object.keys(replies).map((name) => ({ name, rtype: 'promise' })) }],
        nativePromise: async (plugin: string, method: string) => (plugin === 'PhoneContacts' ? replies[method]() : undefined),
      }
    },
    [people, answer] as const,
  )
  await page.goto('/contacts')
}

const OLU = { id: '1', name: 'Olu Baker', given: 'Olu', family: 'Baker', phones: ['07400 123456'], emails: [] }

test('show the phone’s contacts, keep them up to date, then stop', async ({ page, context }) => {
  await onPhone(page, [OLU])
  await expect(page.getByText('Olu Baker')).toBeHidden()
  await page.getByRole('button', { name: 'Show them' }).click()
  await expect(page.getByText('Olu Baker')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Contacts on this phone' })).toBeHidden()

  // Opened again after a change on the phone.
  const again = await context.newPage()
  await again.addInitScript(() => sessionStorage.setItem('allowed', 'granted'))
  await onPhone(again, [{ ...OLU, name: 'Olu Marsh', family: 'Marsh' }])
  await expect(again.getByText('Olu Marsh')).toBeVisible()
  await expect(again.getByText('Olu Baker')).toBeHidden()

  await again.goto('/settings?tab=connections')
  await expect(again.getByText('1 person, last changed')).toBeVisible()
  await again.getByRole('button', { name: 'Stop showing' }).click()
  await expect(again.getByRole('button', { name: 'Show its contacts' })).toBeVisible()
  await again.goto('/contacts')
  await expect(again.getByRole('button', { name: 'Show them' })).toBeVisible()
  await expect(again.getByText('Olu Marsh')).toBeHidden()
})

test('saying no to Android shows nothing', async ({ page }) => {
  await onPhone(page, [OLU], 'denied')
  await page.getByRole('button', { name: 'Show them' }).click()
  await expect(page.getByRole('button', { name: 'Show them' })).toBeEnabled()
  await expect(page.getByText('Olu Baker')).toBeHidden()
  await page.getByRole('button', { name: 'Not now' }).click()
  await page.reload()
  await expect(page.getByRole('heading', { name: 'Contacts', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Show them' })).toBeHidden()
})
