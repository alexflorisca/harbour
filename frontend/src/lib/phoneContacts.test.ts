import { QueryClient } from '@tanstack/react-query'
import { beforeEach, expect, test, vi } from 'vitest'
import { api, ApiError } from '../api'
import { refreshPhoneContacts } from './phoneContacts'

const phone = vi.hoisted(() => ({
  device: vi.fn(),
  read: vi.fn(),
  checkPermissions: vi.fn(),
}))
vi.mock('@capacitor/core', async (real) => ({ ...(await real<object>()), registerPlugin: () => phone }))

const ANA = { id: '1', name: 'Ana Reyes', phones: ['07400 123456'], emails: [] }
const send = vi.spyOn(api, 'sendPhoneContacts')
const status = vi.spyOn(api, 'contactsStatus')

function shown(version: string | null) {
  const phones = version === null ? [] : [{ device: 'pixel', name: 'Pixel', version, at: '', count: 1 }]
  status.mockResolvedValue({ google: true, can_connect: true, saves: true, account: '', only_here: 0, saved: 0, synced_at: null, error: null, phones })
}

const refresh = () => refreshPhoneContacts(new QueryClient())

beforeEach(() => {
  vi.clearAllMocks()
  phone.device.mockResolvedValue({ id: 'pixel', name: 'Pixel' })
  phone.read.mockResolvedValue({ people: [ANA] })
  phone.checkPermissions.mockResolvedValue({ contacts: 'granted' })
  send.mockResolvedValue({ phones: [] })
})

test('contacts are sent again only when they have changed', async () => {
  shown('an older one')
  await refresh()
  expect(send).toHaveBeenCalledExactlyOnceWith('pixel', expect.objectContaining({ people: [ANA], asked: false }))
  shown(send.mock.calls[0][1].version)
  await refresh()
  expect(send).toHaveBeenCalledOnce()
})

test('contacts nobody asked for are never read', async () => {
  shown(null)
  await refresh()
  phone.checkPermissions.mockResolvedValue({ contacts: 'denied' })
  shown('an older one')
  await refresh()
  expect(phone.read).not.toHaveBeenCalled()
})

test('being turned off elsewhere while sending is no failure', async () => {
  shown('an older one')
  send.mockRejectedValue(new ApiError(409, 'Not shown any more'))
  await expect(refresh()).resolves.toBeUndefined()
})
