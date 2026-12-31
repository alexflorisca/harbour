/** Links from elsewhere that Email opens itself, by what shows them (`over` in index.tsx). */

const THREAD = /^#[^?]*\/([0-9a-f]{12,20})$/

/** An email in Gmail, by the address Harbour keeps for it, or an address to write to. */
export function opens(href: string): Record<string, string> | null {
  let u: URL
  try {
    u = new URL(href)
  } catch {
    return null
  }
  if (u.protocol === 'https:' && u.hostname === 'mail.google.com') {
    const thread = u.hash.match(THREAD)?.[1]
    return thread ? { mail: thread } : null
  }
  return u.protocol === 'mailto:' ? { letter: href } : null
}

/** What the page's address says to write to, if it really is an address to write to: anyone can make a link to Harbour that says
 * something else there, and it may be handed to the browser to open. */
export const writeTo = (value: string | null) => (value && /^mailto:/i.test(value) ? value : null)

export interface Letter {
  /** The addresses, as they would be typed. */
  to: string
  cc: string
  bcc: string
  subject: string
  body: string
}

/** What a mailto link says to write. */
export function letter(href: string): Letter {
  const [path, search = ''] = href.replace(/^mailto:/i, '').split(/\?(.*)/s)
  // A plus is itself in these links, unlike in a web address.
  const given = new URLSearchParams(search.replace(/\+/g, '%2B'))
  const fields = new Map([...given].map(([k, v]) => [k.toLowerCase(), v]))
  const field = (name: string) => fields.get(name) ?? ''
  return {
    to: [safely(path), field('to')].filter(Boolean).join(', '),
    cc: field('cc'),
    bcc: field('bcc'),
    subject: field('subject'),
    body: field('body'),
  }
}

function safely(text: string) {
  try {
    return decodeURIComponent(text)
  } catch {
    return text
  }
}
