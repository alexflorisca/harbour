// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { addDays, format } from 'date-fns'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { Task } from '../../api'
import { TaskAsks, WaitChoice, backOn } from './Waiting'

const inDays = (n: number) => format(addDays(new Date(), n), 'yyyy-MM-dd')
const email = { who: 'Dave', link: 'https://mail.google.com/mail/#all/t1', subject: 'Your quote' }
const task = (more: Partial<Task>) => ({ id: 'a', text: 'Get the quote', due: null, done: false, ...more }) as Task
const tap = (name: string | RegExp) => fireEvent.click(screen.queryByRole('menuitem', { name }) ?? screen.getByRole('button', { name }))

function asking(kind: NonNullable<Task['asks']>['kind'], more = {}) {
  const [onChange, onTick] = [vi.fn(), vi.fn()]
  const { container } = render(<TaskAsks task={task({ asks: { kind, ...email, ...more } })} onChange={onChange} onTick={onTick} />)
  return { onChange, onTick, says: container.textContent }
}

afterEach(cleanup)

describe('what a task asks', () => {
  it('ticks only when told to, and otherwise stops asking', () => {
    const { onChange, onTick, says } = asking('looks_done')
    expect(says).toContain('Looks done: Your quote')
    tap('Not yet')
    expect(onChange).toHaveBeenCalledWith({ waiting_until: null })
    expect(onTick).not.toHaveBeenCalled()
    tap('Tick it off')
    expect(onTick).toHaveBeenCalledOnce()
  })

  it('waits three days for a reply when told to', () => {
    const { onChange, says } = asking('wait')
    expect(says).toContain('You emailed Dave. Wait for their reply?')
    tap('Wait')
    expect(onChange).toHaveBeenCalledWith({ waiting_until: inDays(3) })
  })

  it('offers to wait longer, for as long as is picked', () => {
    const { onChange, says } = asking('no_reply')
    expect(says).toContain('No reply from Dave yet.')
    tap('Wait longer')
    expect(onChange).not.toHaveBeenCalled()
    tap(/^In a week/)
    expect(onChange).toHaveBeenCalledWith({ waiting_until: inDays(7) })
  })

  it('makes sense without knowing who', () => {
    expect(asking('no_reply', { who: '' }).says).toContain('Still waiting?')
  })
})

it('a waiting task says who for and when it is back, and can come back now', () => {
  const onChange = vi.fn()
  render(<WaitChoice task={task({ waiting: { ...email, until: inDays(1) } })} onChange={onChange} />)
  tap('Waiting for Dave, back tomorrow')
  tap('Bring it back now')
  expect(onChange).toHaveBeenCalledWith({ waiting_until: null })
})

it('names a day by its weekday only within the week', () => {
  expect(backOn(inDays(2))).toBe(`on ${format(addDays(new Date(), 2), 'EEEE')}`)
  expect(backOn(inDays(7))).toBe(`on ${format(addDays(new Date(), 7), 'd MMMM')}`)
})
