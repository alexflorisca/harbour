import { useMutation } from '@tanstack/react-query'
import { Check, Loader2 } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { api } from '../api'
import { Logo } from '../components/Logo'

const CAN = ['Search and read your notes, emails, documents, Drive files and tasks', 'Save new ones, and change ones already there']
const CANT = 'It never sees your journal, or passwords and bank, card and identity numbers Harbour recognises.'

/** Where Claude sends someone to let it into their Harbour. It opens only on their own network, signed in. */
export default function ConnectClaude({ leave = (to: string) => window.location.assign(to) }: { leave?: (to: string) => void }) {
  const [params] = useSearchParams()
  const asked = (name: string) => params.get(name) ?? ''
  const answer = useMutation({
    mutationFn: (allow: boolean) =>
      api.answerClaude({
        allow,
        response_type: asked('response_type'),
        client_id: asked('client_id'),
        redirect_uri: asked('redirect_uri'),
        code_challenge: asked('code_challenge'),
        code_challenge_method: asked('code_challenge_method'),
        state: asked('state'),
        resource: asked('resource'),
      }),
    onSuccess: ({ go }) => leave(go),
  })
  const busy = answer.isPending || answer.isSuccess

  return (
    <main className="flex h-full flex-col items-center justify-center overflow-y-auto bg-bg p-6">
      <div className="w-full max-w-sm animate-enter space-y-4 rounded-2xl bg-panel p-6 shadow-card">
        <div className="flex items-center gap-2">
          <Logo />
          <span className="font-semibold">Harbour</span>
        </div>
        <h1 className="text-lg font-semibold tracking-tight">Let Claude into your Harbour?</h1>
        <ul className="space-y-2 text-sm text-muted">
          {CAN.map((line) => (
            <li key={line} className="flex gap-2">
              <Check size={16} className="mt-0.5 shrink-0 text-accent" />
              {line}
            </li>
          ))}
        </ul>
        <p className="text-sm text-muted">{CANT}</p>
        <p className="text-sm text-ink">
          Only allow this if you’ve just pressed Connect in Claude yourself. If someone sent you a link here, say no: it would let their
          Claude in.
        </p>
        {answer.isError && (
          <p role="alert" className="text-sm text-danger">
            {(answer.error as Error).message}
          </p>
        )}
        <div className="flex gap-2 pt-1">
          <button disabled={busy} onClick={() => answer.mutate(false)} className="btn-outline flex-1 justify-center">
            No
          </button>
          <button disabled={busy} onClick={() => answer.mutate(true)} className="btn-primary flex flex-1 justify-center">
            {busy && <Loader2 size={15} className="animate-spin" />} Allow
          </button>
        </div>
        <p className="text-xs text-faint">You can disconnect it in Settings → Connections. You’ll go back to claude.ai.</p>
      </div>
    </main>
  )
}
