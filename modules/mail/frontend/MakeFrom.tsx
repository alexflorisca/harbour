import { useQuery } from '@tanstack/react-query'
import { format } from 'date-fns'
import { useMemo } from 'react'
import { toast } from 'sonner'
import type { VoiceAction } from '@/api'
import FoundTasks from '@/components/FoundTasks'
import { plural } from '@/lib/format'
import { useModules } from '@/modules'
import { api, type Conversation } from './api'

/** The subject without its Re: and Fwd:. */
const plainSubject = (subject: string) => subject.replace(/^(\s*(re|fwd?)\s*:)+\s*/i, '').trim() || subject

/**
 * An email made into tasks or an event, linked back to it. It opens at once with the subject, and fills in what the
 * email says while nothing has been changed by hand. Nothing is added until it's confirmed.
 */
export default function MakeFrom({ c, kind, onClose }: { c: Conversation; kind: 'task' | 'event'; onClose: () => void }) {
  const NewEvent = useModules().modules.find((m) => m.NewEvent)?.NewEvent
  const found = useQuery({
    // Read once for both, and again when another message has come. Apart from the ['mail'] queries, which refresh often.
    queryKey: ['mail-to-do', c.id, c.messages.at(-1)?.id],
    queryFn: () => api.toDo(c.id),
    staleTime: Infinity,
    retry: false,
  })
  const title = plainSubject(c.subject)
  const actions = useMemo<VoiceAction[]>(
    () => found.data?.tasks ?? [{ type: 'task', text: title, due: null, time: null, repeat: null, list: null, priority: 0 }],
    [found.data, title],
  )
  const draft = useMemo(() => found.data?.event ?? { title, day: format(new Date(), 'yyyy-MM-dd'), at: null }, [found.data, title])

  if (kind === 'event')
    return NewEvent ? (
      <NewEvent
        draft={draft}
        reading={found.isFetching}
        source={{ title: c.subject, link: c.link }}
        onClose={onClose}
        onAdded={() => toast.success('Added to your calendar')}
      />
    ) : null
  return (
    <FoundTasks
      title="From this email"
      actions={actions}
      reading={found.isFetching && 'Reading the email…'}
      note={found.data?.private ? 'It has a password or code in it, so the AI wasn’t shown it.' : undefined}
      from={{ link: c.link, link_title: c.subject }}
      onAdded={(made) => {
        toast.success(`Added ${plural(made, 'task')}`)
        onClose()
      }}
      onClose={onClose}
    />
  )
}
