import { describe as group, expect, it } from 'vitest'
import { describe } from './archive'

const tally = (t: Partial<Parameters<typeof describe>[0]>) => ({
  archiving: 0,
  archived: 0,
  leaving: [],
  left: [],
  check: [],
  putBack: 0,
  why: '',
  stuck: [],
  ...t,
})

group('the one notification for archiving and unsubscribing', () => {
  it('counts taps on their way, then what is done', () => {
    expect(describe(tally({ archiving: 1 }))).toMatchObject({ title: 'Archiving 1 conversation…', busy: true })
    expect(describe(tally({ archiving: 2, archived: 3 })).title).toBe('Archived 3 conversations, archiving 2…')
    expect(describe(tally({ archived: 5 }))).toMatchObject({ title: 'Archived 5 conversations', busy: false })
  })

  it('names one sender, counts several', () => {
    expect(describe(tally({ leaving: ['Medium'] })).title).toBe('Unsubscribing from Medium…')
    expect(describe(tally({ archived: 1, left: ['Medium', 'Etsy'] })).title).toBe('Archived 1 conversation, unsubscribed from 2 senders')
    expect(describe(tally({ check: [{ sender: 'Etsy', page: 'https://etsy.com/u' }] }))).toMatchObject({
      title: 'Asked Etsy to unsubscribe you',
      description: 'They didn’t confirm it. Harbour keeps their mail out of your inbox either way.',
    })
  })

  it('says what failed once, first, and what worked after it', () => {
    expect(describe(tally({ archived: 2, putBack: 7, why: 'Couldn’t reach Harbour. Check the connection.' }))).toMatchObject({
      title: 'Couldn’t archive 7 conversations',
      description: 'Couldn’t reach Harbour. Check the connection. They’re back in your inbox. Archived 2 conversations.',
      failed: true,
    })
    const stuck = ['Medium', 'Etsy'].map((sender) => ({ sender, why: `${sender} said no` }))
    expect(describe(tally({ stuck }))).toMatchObject({ title: 'Couldn’t unsubscribe from 2 senders', description: 'Etsy said no.' })
    expect(describe(tally({ putBack: 1, why: 'No', stuck: [stuck[0]] })).title).toBe(
      'Couldn’t archive 1 conversation or unsubscribe from Medium',
    )
  })

  it('keeps failures to itself while anything is on its way', () => {
    expect(describe(tally({ archiving: 1, putBack: 7, why: 'No' }))).toMatchObject({
      title: 'Archiving 1 conversation…',
      description: undefined,
      failed: false,
    })
  })
})
