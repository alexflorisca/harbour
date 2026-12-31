import { Fragment } from 'react'
import { keys as named } from '../lib/keys'

/** Keys drawn as keys, with a word between: "G then T", "⌘N or ⌥N". */
export default function Keys({ combo }: { combo: string }) {
  return combo.split(' ').map((part, i) => (
    <Fragment key={i}>
      {i > 0 && ' '}
      {part === 'then' || part === 'or' ? (
        <span className="text-xs text-faint">{part}</span>
      ) : (
        <kbd className="inline-block min-w-5 rounded bg-raised px-1.5 py-0.5 text-center font-sans text-xs text-ink">{named(part)}</kbd>
      )}
    </Fragment>
  ))
}
