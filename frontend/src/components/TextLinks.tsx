// Text with what can be tapped in it as links: files in Google Drive by their names, and phone numbers.

import { FileText, Folder } from 'lucide-react'
import { Fragment, type ReactNode } from 'react'
import { driveParts, hasDriveLink, useDriveNames } from '../lib/driveLinks'
import { phoneParts } from '../lib/phones'

/** How a link among words looks. */
export const LINK = 'text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent'

/** Whether a text has anything to tap in it. */
export const hasLinks = (text: string) => hasDriveLink(text) || phoneParts(text).some((p) => typeof p !== 'string')

/** For words that aren't already part of something tapped; in a row or button that opens something, use `DriveText`. */
export function TextLinks({ text }: { text: string }) {
  return hasDriveLink(text) ? <WithFiles text={text} /> : <PhoneLinks text={text} />
}

function WithFiles({ text }: { text: string }) {
  const { name } = useDriveNames([text])
  return (
    <>
      {driveParts(text).map((p, i) => {
        if (typeof p === 'string') return <PhoneLinks key={i} text={p} />
        const Icon = p.kind === 'Drive folder' ? Folder : FileText
        return (
          <a
            key={i}
            href={p.url}
            target="_blank"
            rel="noopener noreferrer"
            // Beside words that are themselves tapped to edit, it only opens the file.
            onClick={(e) => e.stopPropagation()}
            className={LINK}
          >
            <Icon size="0.9em" aria-hidden className="mr-1 inline align-[-0.1em]" />
            {name(p)}
          </a>
        )
      })}
    </>
  )
}

/** The words with each phone number as a link that calls it. `show` draws the words, for ones that are highlighted. */
export function PhoneLinks({ text, show = (words) => words }: { text: string; show?: (words: string) => ReactNode }) {
  return (
    <>
      {phoneParts(text).map((p, i) =>
        typeof p === 'string' ? (
          <Fragment key={i}>{show(p)}</Fragment>
        ) : (
          <a key={i} href={p.href} onClick={(e) => e.stopPropagation()} className={LINK}>
            {show(p.text)}
          </a>
        ),
      )}
    </>
  )
}
