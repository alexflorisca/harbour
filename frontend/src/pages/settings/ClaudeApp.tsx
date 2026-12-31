// Settings: Harbour in Claude's own apps, and the Claudes connected to it.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { MessageCircle } from 'lucide-react'
import { api } from '../../api'
import { claudePluginUrl } from '../../api/urls'
import { ask } from '../../lib/ask'
import { ago } from '../../lib/format'
import { saveFile } from '../../lib/saveFile'
import { showError } from '../../lib/showError'
import { Card, CodeCopy, Field } from './parts'

const GUIDE = 'https://github.com/alexflorisca/harbour/blob/main/docs/claude.md'

export function ClaudeApp() {
  const qc = useQueryClient()
  const claude = useQuery({ queryKey: ['claude-app'], queryFn: api.claudeApp })
  const disconnect = useMutation({
    mutationFn: api.disconnectClaude,
    onSettled: () => qc.invalidateQueries({ queryKey: ['claude-app'] }),
    onError: showError,
  })
  if (!claude.data) return null
  const { on, address, links } = claude.data

  return (
    <Card
      icon={<MessageCircle size={18} />}
      title="Harbour in Claude"
      description="Ask Claude on your phone to find a recipe and add it to Harbour, or what’s on your shopping list."
    >
      {on ? (
        <>
          <ol className="list-decimal space-y-3 pl-5 text-sm text-muted marker:text-faint">
            <li>
              <button
                onClick={() => void saveFile(claudePluginUrl)}
                className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
              >
                Download the plugin
              </button>{' '}
              on a computer.
            </li>
            <li>
              In Claude, open{' '}
              <a
                href="https://claude.ai/customize/plugins"
                target="_blank"
                rel="noreferrer"
                className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
              >
                Customize → Plugins
              </a>
              , then Add → Upload plugin.
            </li>
            <li>Open the plugin’s Connectors tab, connect Harbour, and allow it on the page that opens here.</li>
          </ol>
          <p className="text-sm text-muted">It then works in Claude on your phone too.</p>
          <Field label="Or add it as a custom connector, with this address">
            <CodeCopy block text={address} />
          </Field>
        </>
      ) : (
        <p className="text-sm text-muted">
          Claude’s apps connect over the internet, and this Harbour isn’t open to them.{' '}
          <a
            href={GUIDE}
            target="_blank"
            rel="noreferrer"
            className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent"
          >
            How to open it to Claude and nobody else
          </a>
        </p>
      )}
      {links.length > 0 && (
        <ul className="divide-y divide-line text-sm">
          {links.map((l) => (
            <li key={l.id} className="flex items-center gap-3 py-2">
              <span className="min-w-0 flex-1 truncate">Connected {ago(l.created_at)}</span>
              <span className="shrink-0 text-xs text-faint">used {ago(l.last_used)}</span>
              <button
                disabled={disconnect.isPending}
                onClick={async () =>
                  (await ask({
                    title: 'Disconnect Claude?',
                    body: 'It can no longer read or add to your Harbour. What it saved stays.',
                    action: 'Disconnect',
                    danger: true,
                  })) && disconnect.mutate(l.id)
                }
                className="tap relative shrink-0 text-xs text-faint hover:text-danger"
              >
                Disconnect
              </button>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
