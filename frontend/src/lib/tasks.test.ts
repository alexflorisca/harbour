import { describe, expect, it } from 'vitest'
import { matchTasks, tasksOnly } from './tasks'

const t = (text: string) => ({ text })

describe('matchTasks', () => {
  it('puts the exact task first', () => {
    const tasks = [t('Plan food shopping trip'), t('Food shop'), t('Shop for food at market')]
    expect(matchTasks(tasks, 'food shop').map((x) => x.text)).toEqual(['Food shop', 'Plan food shopping trip', 'Shop for food at market'])
  })
  it('needs every word', () => {
    expect(matchTasks([t('Call the plumber')], 'call boiler')).toEqual([])
  })
  it('ignores filters, and type:task lists tasks on its own', () => {
    expect(matchTasks([t('Food shop')], 'food type:task')).toHaveLength(1)
    expect(tasksOnly('type:task')).toBe(true)
    expect(matchTasks([t('A'), t('B')], 'type:task')).toHaveLength(2)
    expect(tasksOnly('food')).toBe(false)
  })
})
