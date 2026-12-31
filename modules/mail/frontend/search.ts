import { Mail } from 'lucide-react'
import { api as core } from '@/api'
import { smartDate } from '@/lib/format'
import type { SearchPlace } from '@/module'
import { api, chosenAccount, type Inbox } from './api'
import { KEY } from './archive'

/** Gmail is asked once the typing pauses. */
const PAUSE = 250

const gmail = (q: string) => `/email?${new URLSearchParams({ in: 'all', ...(q ? { q } : {}) })}`

export const search: SearchPlace = {
  id: 'email',
  label: 'Email',
  icon: Mail,
  on: (page) => page.pathname === '/email',
  find: async (q, { qc, caps, here, limit, signal }) => {
    if (!q) return []
    // The account picked on Email holds for a search made there.
    const inbox = qc.getQueryData<Inbox>(KEY)
    const picked = here && chosenAccount()
    const account = picked && inbox?.accounts?.some((a) => a.id === picked) ? picked : undefined
    // Harbour's own copy of the mail answers at once. Gmail takes seconds, and is a tap away for what isn't kept here.
    if (caps?.gmail_connected && !account) {
      const { items } = await core.list({ q, source: 'gmail', limit }, signal)
      const threads = new Set<string>()
      const kept = items.filter((i) => i.email && !threads.has(i.email.link) && threads.add(i.email.link))
      if (kept.length)
        return kept.map((item) => ({
          id: `item:${item.id}`,
          title: item.title,
          item,
          to: `/?item=${item.id}`,
          href: item.email!.link,
        }))
    }
    await new Promise((r) => setTimeout(r, PAUSE))
    signal.throwIfAborted()
    if (inbox && !inbox.granted) return []
    const { threads } = await api.find({ q, place: 'all', account })
    return threads.slice(0, limit).map((t) => ({
      id: `email:${t.id}`,
      title: t.senders.length > 1 ? t.senders.join(', ') : t.sender,
      detail: t.subject,
      note: smartDate(t.at),
      href: t.link,
    }))
  },
  more: (q) => ({
    label: q ? 'All your mail' : 'Sent, spam and labels',
    to: gmail(q),
  }),
}
