import { type ReactNode } from 'react'
import { driveLink } from '../lib/driveLinks'
import { hitRegex, marked } from '../lib/format'
import { LINK, PhoneLinks, TextLinks } from './TextLinks'

const ADDRESS = /((?:https?:\/\/|www\.)[^\s<>()"']+[^\s<>()"'.,;:!?\]])/gi

/** A plain-text email for reading: its web addresses are short links, phone numbers can be called and Drive files go by
 * their names. The words of `query` are highlighted. */
export function LinkedText({ text, query = '' }: { text: string; query?: string }) {
  const re = hitRegex(query)
  const show = (words: string): ReactNode => marked(words, re)
  return (
    <div className="text-[0.9375rem] leading-relaxed break-words whitespace-pre-line">
      {text.split(ADDRESS).map((part, i) => {
        if (i % 2 === 0) return <PhoneLinks key={i} text={part} show={show} />
        if (driveLink(part)) return <TextLinks key={i} text={part} />
        const short = shortUrl(part)
        // Found by a part of the address that isn't shown, it's written out so the match can be seen.
        const words = re && part.search(re) >= 0 && short.search(re) < 0 ? part : short
        return (
          <a
            key={i}
            href={/^https?:/i.test(part) ? part : `https://${part}`}
            target="_blank"
            rel="noopener noreferrer"
            title={part}
            className={LINK}
          >
            {show(words)}
          </a>
        )
      })}
    </div>
  )
}

function shortUrl(url: string) {
  try {
    const u = new URL(url)
    const path = u.pathname.length > 1 ? (u.pathname.length > 24 ? `${u.pathname.slice(0, 24)}…` : u.pathname) : ''
    return u.host.replace(/^www\./, '') + path
  } catch {
    return url
  }
}
