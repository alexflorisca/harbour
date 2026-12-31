interface Completion {
  label: string
  hint: string
  /** The whole search box text once this completion is picked. */
  value: string
}

const TYPES = ['note', 'document', 'pdf', 'image', 'audio', 'task']
const FIXED: Record<string, [string[], string]> = {
  is: [['pinned'], ''],
  todo: [['false', 'true', '*'], 'open, done or any checklist'],
  created: [['today', 'yesterday', 'week', 'month', 'year', 'day-7', 'day-30'], 'added since'],
  updated: [['today', 'yesterday', 'week', 'month', 'year', 'day-7', 'day-30'], 'changed since'],
  has: [['attachment', 'reminder', 'task', 'link'], ''],
}
const TOKEN = /(^|\s)(-?)(?:(tag|in|notebook|type|kind|is|todo|created|updated|has):"?([^\s"]*)|#([\w-]*))$/i

const quote = (v: string) => (/\s/.test(v) ? `"${v}"` : v)

/** Completions for a filter operator being typed at the end of a search: tag:, #, in:, type:, is:, todo:, created:, updated:, has:. */
export function complete(input: string, tags: string[], notebooks: string[]): Completion[] {
  const m = TOKEN.exec(input)
  if (!m) return []
  const before = input.slice(0, m.index + m[1].length)
  const negate = m[2]
  const hash = m[5] !== undefined
  const key = hash ? 'tag' : m[3].toLowerCase()
  const partial = (hash ? m[5] : m[4]).toLowerCase()
  const options: [string[], string] =
    key === 'tag' ? [tags, 'tag'] : key === 'in' || key === 'notebook' ? [notebooks, 'notebook'] : (FIXED[key] ?? [TYPES, 'type'])
  const [names, hint] = options
  return names
    .filter((n) => n.toLowerCase().includes(partial) && n.toLowerCase() !== partial)
    .sort((a, b) => Number(!a.toLowerCase().startsWith(partial)) - Number(!b.toLowerCase().startsWith(partial)) || a.localeCompare(b))
    .slice(0, 6)
    .map((n) => {
      const token = hash && !/\s/.test(n) ? `#${n}` : `${key === 'notebook' ? 'in' : key}:${quote(n)}`
      return { label: n, hint, value: `${before}${negate}${token} ` }
    })
}
