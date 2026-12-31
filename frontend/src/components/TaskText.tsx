// A task's words, with the people, notes, plants and files they name picked out.

import type { MouseEvent } from 'react'
import { Link } from 'react-router-dom'
import type { Task } from '../api'
import { mentionParts } from '../lib/mentions'
import { linkClicked, openInside } from '../lib/openLink'
import { overAt, useOver } from '../lib/over'
import { TextLinks } from './TextLinks'

/** Each name opens who or what it names, over the page. In a row that opens the task, see `.under-links`. */
export function TaskLinks({ task }: { task: Pick<Task, 'text' | 'mentions'> }) {
  const top = useOver().at(-1)
  /** On Sam's own card, "@Sam" has nothing more to open, so a tap on it is on the task. */
  const isOpen = (to: string) => {
    const what = top && overAt(to)
    return !!what && what.kind === top.kind && what.id === top.id
  }
  return (
    <>
      {mentionParts(task.text, task.mentions).map((p, i) =>
        typeof p === 'string' ? (
          <TextLinks key={i} text={p} />
        ) : isOpen(p.to) ? (
          <span key={i} className="text-accent">
            @{p.name}
          </span>
        ) : p.to.startsWith('/') ? (
          <Link key={i} to={p.to} onClick={openName} className="mention hover:underline">
            @{p.name}
          </Link>
        ) : (
          <a key={i} href={p.to} target="_blank" rel="noopener noreferrer" onClick={openName} className="mention hover:underline">
            @{p.name}
          </a>
        ),
      )}
    </>
  )
}

/** Beside words that are themselves tapped, it only opens what it names: a note too, which from other lists is a page. */
function openName(e: MouseEvent) {
  e.stopPropagation()
  const href = linkClicked(e.nativeEvent)
  if (href && openInside(href, true)) e.preventDefault()
}
