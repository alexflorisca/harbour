/** Someone an answer can open: how it writes their name, and their addresses. */
export interface Named {
  said: string | null
  emails: string[]
}

export type Part<P extends Named = Named> =
  | { kind: 'text'; text: string }
  /** Source marks, with what they must stay on a line with: the word before them and the full stop after. */
  | { kind: 'marks'; before: Part<P> | null; ns: number[]; after: string }
  | { kind: 'person'; text: string; person: P }
  | { kind: 'address'; text: string }

const MARKS = String.raw`[ ]*(?:\[\d+\][ ]*)*\[\d+\][.,;:!?)]*`
const ADDRESS = String.raw`[\w.+'-]+@[\w-]+(?:\.[\w-]+)+`

/** Longer than this, a word before a mark may need the whole line to itself on a phone. */
const SHORT = 20

const escaped = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')

/** Splits an answer's words into what can be opened (its [n] marks, people, addresses) and the text between. */
export function answerParts<P extends Named>(text: string, known: (n: number) => boolean, people: P[]): Part<P>[] {
  // The longest name first, so "Ana Reyes-Holt" isn't cut short by "Ana Reyes".
  const names = people.flatMap((p) => (p.said ? [p.said] : [])).sort((a, b) => b.length - a.length)
  const patterns = [MARKS, ADDRESS, ...(names.length ? [`(?<![\\p{L}\\p{N}_])(?:${names.map(escaped).join('|')})(?![\\p{L}\\p{N}_])`] : [])]
  const parts: Part<P>[] = []
  const say = (words: string) => {
    const last = parts.at(-1)
    if (!words) return
    if (last?.kind === 'text') last.text += words
    else parts.push({ kind: 'text', text: words })
  }
  let at = 0
  for (const m of text.matchAll(new RegExp(patterns.join('|'), 'giu'))) {
    say(text.slice(at, m.index))
    at = m.index + m[0].length
    const found = m[0]
    if (/^[ ]*\[/.test(found)) {
      const ns = [...found.matchAll(/\[(\d+)\]/g)].map((d) => Number(d[1]))
      if (ns.every(known)) parts.push({ kind: 'marks', before: wordBefore(parts), ns, after: found.slice(found.lastIndexOf(']') + 1) })
      else say(found)
    } else if (found.includes('@')) {
      const person = people.find((p) => p.emails.includes(found.toLowerCase()))
      parts.push(person ? { kind: 'person', text: found, person } : { kind: 'address', text: found })
    } else {
      const person = people.find((p) => p.said?.toLowerCase() === found.toLowerCase())
      if (person) parts.push({ kind: 'person', text: found, person })
      else say(found)
    }
  }
  say(text.slice(at))
  return parts
}

/** Takes the last word off the parts so far, when it's short enough to share a line with a mark. */
function wordBefore<P extends Named>(parts: Part<P>[]): Part<P> | null {
  const last = parts.at(-1)
  if (!last || last.kind === 'marks') return null
  if (last.kind !== 'text') return last.text.length <= SHORT ? parts.pop()! : null
  const word = last.text.match(/\S+$/)?.[0]
  if (!word || word.length > SHORT) return null
  last.text = last.text.slice(0, -word.length)
  if (!last.text) parts.pop()
  return { kind: 'text', text: word }
}
