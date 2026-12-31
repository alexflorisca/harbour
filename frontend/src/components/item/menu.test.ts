import { expect, test } from 'vitest'
import type { Item } from '../../api'
import { menuFor } from './menu'

const nothing = () => {}

const labels = (tags: string[]) =>
  menuFor({ id: 'a', kind: 'note', tags, files: [], summary: '', icon: '' } as unknown as Item, {
    ai: true,
    laidOutByModule: false,
    modules: [],
    action: () => async () => {},
    trash: async () => true,
    layOut: async () => {},
    onSummarise: nothing,
    onAddTask: nothing,
    onIcon: nothing,
    onHistory: nothing,
    onTrashed: nothing,
    driveActions: [],
  })
    .filter((a) => !!a)
    .map((a) => a.label)

test('a receipt is not offered what only suits a written note', () => {
  expect(labels([])).toEqual(['Summarise', 'Auto-organise', 'Add an icon', 'Version history', 'Move to trash'])
  expect(labels(['receipt'])).toEqual(['Version history', 'Move to trash'])
})
