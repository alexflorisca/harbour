import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { PlaceholderRows } from '@/components/Placeholder'
import SheetHeader from '@/components/SheetHeader'
import Sheet from '@/components/Sheet'
import { plural, smartDate } from '@/lib/format'
import { showError } from '@/lib/showError'
import { api, type LeftList } from './api'
import { KEY } from './archive'

/** The senders unsubscribed from, what has been kept out since, and a way to let one back in. */
export function LeftSheet({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient()
  const left = useQuery({ queryKey: ['mail', 'left'], queryFn: api.left })
  const allow = useMutation({
    mutationFn: (l: LeftList) => api.allowList(l.list),
    onSuccess: ({ restored }, l) => {
      toast(`Mail from ${l.sender} comes to your inbox again`, {
        description: restored ? `Put ${plural(restored, 'email')} back.` : 'If they’ve taken you off their list, sign up with them again.',
      })
      qc.invalidateQueries({ queryKey: KEY })
    },
    onError: showError,
  })
  const state = (l: LeftList) =>
    [
      l.status === 'check'
        ? 'They didn’t confirm it'
        : l.status === 'other'
          ? 'You didn’t ask to leave this one, so it comes to your inbox again'
          : `Unsubscribed ${smartDate(l.at)}`,
      l.kept > 0 && `${plural(l.kept, 'email')} kept out${l.status === 'other' ? '' : ' since'}`,
    ]
      .filter(Boolean)
      .join(' · ')
  return (
    <Sheet label="Unsubscribed" onClose={onClose} size="lg">
      <SheetHeader title="Unsubscribed" onClose={onClose} />
      <p className="mt-1 text-sm text-muted">
        If they write again, Harbour archives it and unsubscribes again. Orders, receipts and the same company’s other mailings still come
        through.
      </p>
      <div className="-mx-5 mt-3 min-h-0 flex-1 overflow-y-auto px-5">
        {left.isLoading && <PlaceholderRows />}
        {left.isError && <p className="py-4 text-sm text-muted">Couldn’t load the list. {(left.error as Error).message}</p>}
        <ul className="divide-y divide-line/60">
          {left.data?.lists.map((l) => (
            <li key={l.list} className="flex items-center gap-2 py-2.5">
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-medium" title={l.address}>
                  {l.sender}
                </span>
                <span className="block truncate text-xs text-muted">{state(l)}</span>
              </span>
              {l.status === 'check' && l.page && (
                <a href={l.page} target="_blank" rel="noreferrer" className="pill">
                  Open page
                </a>
              )}
              <button
                onClick={() => allow.mutate(l)}
                disabled={allow.isPending}
                aria-label={l.status === 'other' ? `Put back mail from ${l.sender}` : `Allow mail from ${l.sender} again`}
                className="pill"
              >
                {l.status === 'other' ? 'Put back' : 'Allow again'}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </Sheet>
  )
}
