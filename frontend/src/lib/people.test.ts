// @vitest-environment happy-dom
import { onlineManager, QueryClient } from '@tanstack/react-query'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { api, type Contact } from '../api'
import { ApiError } from '../api/client'
import { EVERYONE, findPeople, listed } from './people'

const person = (id: string, name: string, more: Partial<Contact> = {}) => ({ id, name, phones: '', emails: [], ...more }) as Contact
const SAM = person('own:1', 'Sam Example', { org: 'Harbour Heating', phones: '07700 900123', emails: ['sam@example.com'] })
const ZOE = person('own:2', 'Zoë Example')

const keeping = (...people: Contact[]) => {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  qc.setQueryData([...EVERYONE, ''], people)
  return qc
}
afterEach(() => {
  onlineManager.setOnline(true)
  vi.restoreAllMocks()
})

describe('finding people', () => {
  it('looks at those on the device with no connection', async () => {
    onlineManager.setOnline(false)
    const asked = vi.spyOn(api, 'contacts')
    const qc = keeping(SAM, ZOE)
    expect(await findPeople(qc, 'zoe')).toEqual([ZOE])
    expect(await findPeople(qc, 'sam heating')).toEqual([SAM])
    expect(await findPeople(qc, '900123')).toEqual([SAM])
    expect(await findPeople(qc, '')).toEqual([SAM, ZOE])
    expect(asked).not.toHaveBeenCalled()
    await expect(findPeople(new QueryClient(), 'sam')).rejects.toThrow('aren’t on this device')
  })

  it('looks at them too when the server turns out not to answer', async () => {
    vi.spyOn(api, 'contacts').mockRejectedValue(new ApiError(0, 'Couldn’t reach Harbour.'))
    expect(await findPeople(keeping(SAM, ZOE), 'sam')).toEqual([SAM])
  })

  it('otherwise takes the server’s answer, which knows more, such as nicknames', async () => {
    vi.spyOn(api, 'contacts').mockResolvedValue([ZOE])
    expect(await findPeople(keeping(SAM, ZOE), 'sam')).toEqual([ZOE])
  })
})

it('finds someone in the lists by id or by address', () => {
  const qc = keeping(SAM, ZOE)
  expect(listed(qc, 'own:1')).toBe(SAM)
  expect(listed(qc, 'mail:Sam@example.com')).toBe(SAM)
  expect(listed(qc, 'mail:nobody@example.com')).toBeUndefined()
})
