import { useQuery } from '@tanstack/react-query'
import { api } from '../../../api'
import { FixLink, Problem } from './Problem'
import { INSTANT_EMAIL_GUIDE } from './services'

/** Says when Gmail, set up to tell Harbour of new email, isn't doing so. Setting it up is in the guide, not here: whoever
 * runs the server does it once for everyone. */
export function InstantEmailProblem() {
  const { data } = useQuery({ queryKey: ['google', 'push'], queryFn: api.gmailPush })
  if (!data?.error) return null
  return (
    <Problem>
      <span className="min-w-0 flex-1 break-words">
        Gmail isn’t telling Harbour about new email, so Harbour asks every few seconds instead. The reason: {data.error}
      </span>
      <FixLink href={INSTANT_EMAIL_GUIDE}>Open the guide</FixLink>
    </Problem>
  )
}
