// Settings → Connections → AI: which AI Harbour asks (Claude, ChatGPT, Gemini...), its model and its key.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, Sparkles } from 'lucide-react'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'
import Choose from '../../components/Choose'
import { api, type Capabilities } from '../../api'
import { Card, Field } from './parts'

const input = 'field'

export function AiCard({ cc }: { cc: Capabilities['claude_code'] }) {
  const qc = useQueryClient()
  const settings = useQuery({ queryKey: ['ai-settings'], queryFn: api.aiSettings })
  const current = settings.data?.provider
  const [pick, setPick] = useState<string | null>(null)
  const chosen = pick ?? current ?? 'claude'
  const p = settings.data?.providers.find((x) => x.id === chosen)
  const [key, setKey] = useState('')
  const [model, setModel] = useState('')
  const [url, setUrl] = useState('')

  // A different provider starts from what it has saved.
  useEffect(() => {
    setKey('')
    setModel(p?.model ?? '')
    setUrl(p?.base_url ?? '')
  }, [p?.id, p?.model, p?.base_url])

  const canList = !!p && (p.has_key || !p.needs_key) && (!p.custom_url || !!p.base_url)
  const models = useQuery({
    queryKey: ['ai-models', chosen, p?.has_key, p?.base_url],
    queryFn: () => api.aiModels(chosen),
    enabled: canList,
    staleTime: 10 * 60_000,
  })

  const save = useMutation({
    mutationFn: (body: { api_key?: string }) =>
      api.setAi({
        provider: chosen,
        model: model.trim() || '',
        ...(body.api_key !== undefined ? { api_key: body.api_key } : key.trim() ? { api_key: key.trim() } : {}),
        ...(p?.custom_url || chosen === 'ollama' ? { base_url: url.trim() } : {}),
      }),
    onSuccess: (data) => {
      qc.setQueryData(['ai-settings'], data)
      qc.invalidateQueries({ queryKey: ['capabilities'] })
      qc.invalidateQueries({ queryKey: ['ai-models', chosen] })
      setKey('')
      setPick(null)
      const now = data.providers.find((x) => x.id === data.provider)
      toast.success(`Harbour now asks ${now?.name ?? 'the AI'}`, {
        description: data.available ? undefined : 'It isn’t set up yet, so Harbour uses its own simpler versions.',
      })
    },
    onError: (e) => toast.error('Couldn’t change that', { description: (e as Error).message }),
  })

  const check = useMutation({
    mutationFn: api.testAi,
    onSuccess: (r) =>
      r.ok ? toast.success('It works', { description: r.message }) : toast.error('That didn’t work', { description: r.message }),
    onError: (e) => toast.error('Couldn’t check', { description: (e as Error).message }),
  })

  const active = settings.data?.providers.find((x) => x.id === current)
  const dirty = chosen !== current || !!key.trim() || model.trim() !== (p?.model ?? '') || url.trim() !== (p?.base_url ?? '')

  return (
    <Card
      icon={<Sparkles size={18} />}
      title="AI"
      description="Choose the AI that writes titles, summaries and tags, answers your questions and reads photos: Claude, ChatGPT, Gemini and more."
    >
      {active && (
        <p className="text-sm">
          {settings.data?.available ? (
            <>
              Harbour asks <strong>{active.name}</strong> <span className="text-muted">({active.model})</span>.
            </>
          ) : (
            <>
              <strong>{active.name}</strong> isn’t set up yet, so Harbour uses its own simpler versions.
            </>
          )}
        </p>
      )}

      <Field label="AI">
        <Choose
          label="AI provider"
          value={chosen}
          options={(settings.data?.providers ?? []).map((x) => ({
            value: x.id,
            label: x.name + (x.id === current ? ' (in use)' : x.has_key ? ' (key saved)' : ''),
          }))}
          onChange={setPick}
        />
      </Field>

      {p?.note && <p className="text-sm text-muted">{p.note}</p>}

      {p?.id === 'claude_code' ? (
        <ClaudeCodeStatus cc={current === 'claude_code' ? cc : undefined} />
      ) : (
        p && (
          <>
            {(p.custom_url || p.id === 'ollama') && (
              <Field label="Address">
                <input
                  className={input}
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  aria-label="Address"
                  placeholder={p.custom_url ? 'https://api.example.com/v1' : 'http://localhost:11434/v1'}
                  inputMode="url"
                  autoComplete="off"
                />
              </Field>
            )}
            {p.takes_key && (
              <Field label={p.needs_key ? 'API key' : 'API key (if it needs one)'}>
                <input
                  className={input}
                  type="password"
                  aria-label="API key"
                  value={key}
                  onChange={(e) => setKey(e.target.value)}
                  placeholder={p.key_hint ? `Saved (${p.key_hint}). Paste a new one to replace it.` : 'Paste your API key'}
                  autoComplete="off"
                />
                <p className="mt-1 flex flex-wrap gap-x-3 text-xs text-faint">
                  {p.keys_url && (
                    <a
                      className="tap text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
                      href={p.keys_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {p.id === 'ollama' ? 'Get Ollama' : 'Get a key'}
                    </a>
                  )}
                  {p.has_key && !p.key_saved && p.key_env && <span>Using {p.key_env} from the server.</span>}
                  {p.key_saved && (
                    <button type="button" className="hover:text-ink hover:underline" onClick={() => save.mutate({ api_key: '' })}>
                      Remove saved key
                    </button>
                  )}
                </p>
              </Field>
            )}
          </>
        )
      )}

      {p && (
        <Field label="Model">
          <input
            className={input}
            value={model}
            onChange={(e) => setModel(e.target.value)}
            aria-label="Model"
            placeholder={p.default_model || 'Model name'}
            list={`ai-models-${p.id}`}
            autoComplete="off"
          />
          <datalist id={`ai-models-${p.id}`}>
            {models.data?.models.map((m) => (
              <option key={m} value={m} />
            ))}
          </datalist>
          <p className="mt-1 text-xs text-faint">
            {models.isFetching
              ? 'Looking up models…'
              : models.data?.models.length
                ? `${models.data.models.length} models available. Start typing to pick one.`
                : models.data?.error
                  ? models.data.error
                  : p.default_model
                    ? `Leave as ${p.default_model} unless you want another.`
                    : 'The name of the model to use.'}
          </p>
        </Field>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <button type="button" disabled={!p || save.isPending || !dirty} onClick={() => save.mutate({})} className="btn-primary btn-small">
          {save.isPending && <Loader2 size={14} className="mr-1 inline animate-spin" />}
          {chosen !== current ? `Use ${p?.name.split(' (')[0] ?? 'this'}` : 'Save'}
        </button>
        {chosen === current && settings.data?.available && (
          <button type="button" disabled={check.isPending} onClick={() => check.mutate()} className="btn-outline btn-small">
            {check.isPending ? 'Asking…' : 'Test it'}
          </button>
        )}
      </div>
      <p className="text-xs text-faint">Keys are kept on the server, in your library’s database, and never shown again here.</p>
    </Card>
  )
}

function ClaudeCodeStatus({ cc }: { cc: Capabilities['claude_code'] }) {
  if (!cc) {
    return (
      <p className="rounded-lg bg-raised px-3 py-2 text-sm">
        Claude Code needs to be installed and signed in on the computer Harbour runs on. Use counts towards your plan’s monthly credit for
        apps and scripts. Harbour never sees your Claude login.
      </p>
    )
  }
  return (
    <>
      <p className="text-sm text-muted">
        {cc.signed_in && `Signed in${cc.plan ? ` (${cc.plan})` : ''}. Harbour asks Claude through your plan.`}
        {cc.installed === false && 'Claude Code isn’t installed on that computer. Until it is, Harbour uses its own simpler versions.'}
        {cc.installed && !cc.signed_in && 'Not signed in. Until you are, Harbour uses its own simpler versions.'}
      </p>
      {!cc.signed_in && (
        <p className="rounded-lg bg-raised px-3 py-2 text-sm">
          {cc.installed === false ? (
            <>
              Install Claude Code from{' '}
              <a
                className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
                href="https://claude.com/claude-code"
                target="_blank"
                rel="noreferrer"
              >
                claude.com/claude-code
              </a>
              , then run{' '}
            </>
          ) : (
            <>On that computer, open Terminal and run </>
          )}
          <code className="rounded bg-panel px-1">claude</code> to sign in with your Claude account. This page notices within a minute.
        </p>
      )}
      {cc.error && <p className="text-xs text-muted">{cc.error}</p>}
    </>
  )
}
