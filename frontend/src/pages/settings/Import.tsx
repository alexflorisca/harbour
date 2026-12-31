import { Globe, Mail } from 'lucide-react'
import { useEffect, useRef } from 'react'
import type { Capabilities } from '../../api'
import { ago } from '../../lib/format'
import { bookmarklet } from '../Clip'
import { Card, CodeCopy, Field } from './parts'

export function EmailIn({ mail }: { mail: Capabilities['mail'] }) {
  return (
    <Card
      icon={<Mail size={18} />}
      title="Email in"
      description="Forward emails to Harbour, or filter them into a folder, and they become notes with their attachments."
    >
      {mail ? (
        <>
          <p className="text-sm">
            Checking the <strong>{mail.folder}</strong> folder of {mail.user} every 5 minutes
            {mail.checked_at && <span className="text-muted"> · last checked {ago(mail.checked_at)}</span>}.
          </p>
          {mail.error && <p className="text-sm text-danger">Last check didn’t go through: {mail.error}</p>}
          <p className="text-xs text-faint">
            In Gmail, mail sent to {mail.user.replace('@', '+recall@')} can go there with a filter that applies the label “{mail.folder}”.
            Only mail from {mail.user} is imported, plus any senders in HARBOUR_IMAP_ALLOWED_SENDERS.
          </p>
        </>
      ) : (
        <>
          <p className="text-sm text-muted">
            Add these to the server’s .env and restart it. Use an app password, not your account password.
          </p>
          <CodeCopy
            block
            text={
              'HARBOUR_IMAP_HOST=imap.gmail.com\nHARBOUR_IMAP_USER=you@gmail.com\nHARBOUR_IMAP_PASSWORD=app-password\nHARBOUR_IMAP_FOLDER=Harbour'
            }
          />
        </>
      )}
    </Card>
  )
}

export function WebClipper() {
  const link = useRef<HTMLAnchorElement>(null)
  // React refuses javascript: URLs in href, so the bookmarklet's address is set on the element directly.
  useEffect(() => {
    link.current?.setAttribute('href', bookmarklet(window.location.origin))
  }, [])
  return (
    <Card icon={<Globe size={18} />} title="Web clipper" description="Save any web page as a searchable note, with its text and address.">
      <Field label="Drag this to your bookmarks bar">
        <a
          ref={link}
          onClick={(e) => e.preventDefault()}
          className="press inline-flex cursor-grab items-center gap-1.5 rounded-full border border-line bg-raised px-3 py-1.5 text-sm font-medium"
        >
          <Globe size={14} className="text-accent" /> Save to Harbour
        </a>
      </Field>
      <p className="text-xs text-faint">
        Click it on any page to save it. Select some text first to keep that passage at the top. Pages you’re signed in to work too, because
        the clipper saves what your browser shows.
      </p>
      <Field label="Chrome extension">
        <p className="text-sm text-muted">
          Adds a toolbar button, the Alt+Shift+S shortcut and a right-click Save to Harbour, with a notebook and tags. In
          chrome://extensions turn on Developer mode, click Load unpacked and pick the <code>extension/chrome</code> folder of Harbour’s
          code.
        </p>
      </Field>
    </Card>
  )
}
