import { Mail } from 'lucide-react'
import { defineModule } from '@/module'
import { download, THREADS } from './ahead'
import { api } from './api'
import { opens } from './links'
import MailPage from './Mail'
import { OpenEmail, OpenLetter } from './Overlay'
import { search } from './search'
import { Theirs } from './Theirs'
import WaitingPage from './Waiting'

const mail = defineModule({
  name: 'mail',
  optional: {
    icon: Mail,
    label: 'Email',
    description:
      'Your Gmail inbox sorted into the people who matter, newsletters and receipts, with a summary and one tap to clear what’s done.',
  },
  offline: { keep: [['mail']], keepLater: [THREADS], download },
  search,
  pages: [
    { path: '/email', element: <MailPage />, name: 'Email' },
    { path: '/email/waiting', element: <WaitingPage />, name: 'Who’s waiting' },
  ],
  links: [{ icon: Mail, label: 'Email', key: 'e', to: '/email', position: 3, home: { row: 'Daily', position: 10 }, group: 'Daily', rail: true, palette: true }],
  shortcuts: {
    title: 'Email',
    keys: [
      ['C', 'Write an email'],
      ['E', 'Archive'],
      ['L', 'Reply later, or remind me'],
      ['R', 'Reply'],
      ['F', 'Forward'],
      ['S', 'Star'],
      ['U', 'Mark as unread'],
      ['⌘⌫', 'Move to trash'],
      ['⌘↵', 'Send'],
    ],
  },
  opens,
  over: { mail: { View: OpenEmail }, letter: { View: OpenLetter } },
  PersonMail: Theirs,
  waiting: { key: ['mail', 'waiting'], load: async () => (await api.waiting()).people },
})

export default mail
