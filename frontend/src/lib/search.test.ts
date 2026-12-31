import { describe, expect, it } from 'vitest'
import { forNotesOnly, says } from './search'

describe('says', () => {
  it('needs every word, in any order and from any of the texts', () => {
    expect(says('fern boston', 'Boston fern', null)).toBe(true)
    expect(says('fern shade', 'Boston fern', 'Likes shade')).toBe(true)
    expect(says('fern sun', 'Boston fern', 'Likes shade')).toBe(false)
  })
  it('ignores case, accents and curly apostrophes', () => {
    expect(says("CAFE mia's", 'Mia’s café')).toBe(true)
  })
  it('matches a word still being typed', () => expect(says('fer', 'Boston fern')).toBe(true))
  it('finds everything when nothing is asked', () => expect(says('', 'Boston fern')).toBe(true))
})

describe('forNotesOnly', () => {
  it('knows the operators', () => {
    for (const q of ['tag:bills', 'boiler #home', '-is:pinned', 'in:"My car"']) expect(forNotesOnly(q)).toBe(true)
  })
  it('leaves ordinary words alone', () => {
    for (const q of ['fern', 'call at 10:30', 'mia: school', 'https://docs.google.com/document/d/abc/edit'])
      expect(forNotesOnly(q)).toBe(false)
  })
})
