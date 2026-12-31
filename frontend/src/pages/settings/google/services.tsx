import { CalendarDays, HardDrive, Mail, Users } from 'lucide-react'
import { type ReactNode } from 'react'
import { type GoogleService } from '../../../api'

export const GOOGLE_SERVICES = [
  { key: 'gdrive_connected', label: 'Drive', icon: <HardDrive size={14} />, api: 'Google Drive API' },
  { key: 'gmail_connected', label: 'Gmail', icon: <Mail size={14} />, api: 'Gmail API' },
  { key: 'calendar_connected', label: 'Calendar', icon: <CalendarDays size={14} />, api: 'Google Calendar API' },
  { key: 'contacts_connected', label: 'Contacts', icon: <Users size={14} />, api: 'People API' },
] as const

export const listed = (words: string[]) => words.join(', ').replace(/, ([^,]*)$/, ' and $1')

export const ACCOUNT_SERVICES: { key: GoogleService; label: string; icon: ReactNode; api: string }[] = [
  { key: 'gmail', label: 'Gmail', icon: <Mail size={14} />, api: 'Gmail API' },
  { key: 'drive', label: 'Drive', icon: <HardDrive size={14} />, api: 'Google Drive API' },
  { key: 'calendar', label: 'Calendar', icon: <CalendarDays size={14} />, api: 'Google Calendar API' },
]

/** What's wrong with an account, without being told to go to Settings: Reconnect is right beside it here. */
export const withoutTheWay = (error: string) => error.replace(/\s*Reconnect \S+ in Settings\.$/, '') || 'Google needs you to sign in again.'

/** How Gmail is set up to tell Harbour of new email, once for everyone on the server. */
export const INSTANT_EMAIL_GUIDE = 'https://github.com/alexflorisca/harbour/blob/main/docs/google.md#6-have-new-email-arrive-at-once'
