import { useQuery } from '@tanstack/react-query'
import { format } from 'date-fns'
import { useMemo } from 'react'
import { toast } from 'sonner'
import { useModules } from '@/modules'
import { api, type Conversation } from './api'

/** The subject without its Re: and Fwd:. */
const plainSubject = (subject: string) => subject.replace(/^(\s*(re|fwd?)\s*:)+\s*/i, '').trim() || subject

/**
 * An email made into an event, linked back to it. It opens at once with the subject, and fills in what the email says
 * while nothing has been changed by hand. Nothing is added until it's confirmed.
 */
export default function MakeEvent({ c, onClose }: { c: Conversation; onClose: () => void }) {
  const NewEvent = useModules().modules.find((m) => m.NewEvent)?.NewEvent
  const found = useQuery({
    // Read again when another message has come. Apart from the ['mail'] queries, which refresh often.
    queryKey: ['mail-event', c.id, c.messages.at(-1)?.id],
    queryFn: () => api.foundEvent(c.id),
    staleTime: Infinity,
    retry: false,
  })
  const title = plainSubject(c.subject)
  const draft = useMemo(() => found.data?.event ?? { title, day: format(new Date(), 'yyyy-MM-dd'), at: null }, [found.data, title])
  return NewEvent ? (
    <NewEvent
      draft={draft}
      reading={found.isFetching}
      source={{ title: c.subject, link: c.link }}
      onClose={onClose}
      onAdded={() => toast.success('Added to your calendar')}
    />
  ) : null
}
