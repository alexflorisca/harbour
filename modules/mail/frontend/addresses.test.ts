import { describe, expect, it } from 'vitest'
import { line, parsePeople, settle, withPeople } from './addresses'

describe('address lines', () => {
  it('reads typed and pasted addresses', () => {
    expect(parsePeople('ann@example.com')).toEqual([{ name: '', address: 'ann@example.com' }])
    expect(parsePeople('"Lee, Sam" <sam@example.com>, Bo Li <bo@example.co.uk>; ann@example.com\n')).toEqual([
      { name: 'Lee, Sam', address: 'sam@example.com' },
      { name: 'Bo Li', address: 'bo@example.co.uk' },
      { name: '', address: 'ann@example.com' },
    ])
    expect(parsePeople('')).toEqual([])
  })

  it('says when something isn’t an address', () => {
    for (const text of ['sam', 'sam@', 'sam@example', 'a..b@example.com', 'sam@example.com and bo']) expect(parsePeople(text)).toBeNull()
  })

  it('keeps each person once, and unfinished text as typed', () => {
    const l = withPeople(line([{ name: 'Sam', address: 'sam@example.com' }]), [{ name: '', address: 'SAM@example.com' }])
    expect(l.people).toHaveLength(1)
    expect(settle({ ...l, draft: 'ann@example.com' })).toEqual({ people: [...l.people, { name: '', address: 'ann@example.com' }], draft: '' })
    expect(settle({ ...l, draft: 'ann@' }).draft).toBe('ann@')
  })
})
