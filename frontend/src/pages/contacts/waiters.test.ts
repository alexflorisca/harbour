import { expect, it } from 'vitest'
import type { Contact } from '../../api'
import { waiters } from './waiters'

it('names who has waited longest, each person once', () => {
  const sam = { id: 'sam', name: 'Sam Example', given: 'Sam', emails: ['sam@example.com', 'sam@work.example'] } as Contact
  const wait = (address: string) => ({ address, name: 'S. Example', link: address })
  expect(waiters([wait('sam@example.com'), wait('sam@work.example'), wait('new@example.com')], [sam])).toEqual({
    first: [
      { name: 'Sam', link: 'sam@example.com' },
      { name: 'S. Example', link: 'new@example.com' },
    ],
    more: 0,
  })
  const four = waiters(['a@x.example', 'b@x.example', 'c@x.example', 'd@x.example'].map(wait), [])
  expect([four.first.length, four.more]).toEqual([2, 2])
})
