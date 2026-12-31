import { describe, expect, it } from 'vitest'
import { complete } from './operators'

const tags = ['bills', 'bristol', 'tax return']
const notebooks = ['Finance', 'Home']

describe('complete', () => {
  it('completes tags after # and tag:', () => {
    expect(complete('council #b', tags, notebooks).map((c) => c.value)).toEqual(['council #bills ', 'council #bristol '])
    expect(complete('tag:tax', tags, notebooks)[0].value).toBe('tag:"tax return" ')
    expect(complete('-tag:bi', tags, notebooks)[0].value).toBe('-tag:bills ')
  })

  it('completes notebooks and types', () => {
    expect(complete('rent in:fi', tags, notebooks)[0].value).toBe('rent in:Finance ')
    expect(complete('type:p', tags, notebooks).map((c) => c.label)).toEqual(['pdf'])
  })

  it('stays quiet when nothing is being typed or the value is complete', () => {
    expect(complete('council tax', tags, notebooks)).toEqual([])
    expect(complete('tag:bills', tags, notebooks)).toEqual([])
    expect(complete('tag:bills ', tags, notebooks)).toEqual([])
  })
})

describe('newer operators', () => {
  it('completes todo:, created: and has:', () => {
    expect(complete('todo:f', [], []).map((c) => c.value)).toEqual(['todo:false '])
    expect(complete('bills created:we', [], []).map((c) => c.value)).toEqual(['bills created:week '])
    expect(complete('has:att', [], []).map((c) => c.value)).toEqual(['has:attachment '])
  })
})
