import { Bot } from 'lucide-react'
import { Card, CodeCopy, Field } from './parts'

export function AgentAccess({ mcpUrl, backendDir, authRequired }: { mcpUrl: string; backendDir: string; authRequired: boolean }) {
  const header = authRequired ? ' --header "Authorization: Bearer $HARBOUR_APP_TOKEN"' : ''
  return (
    <Card
      icon={<Bot size={18} />}
      title="AI agents (MCP)"
      description="Let Claude and other MCP clients search, read and add to your notes."
    >
      <Field label="Claude Code">
        <CodeCopy block text={`claude mcp add --transport http harbour ${mcpUrl}${header}`} />
      </Field>
      <Field label="Any MCP client (streamable HTTP)">
        <CodeCopy block text={mcpUrl} />
      </Field>
      <Field label="Claude Desktop or other local clients (stdio)">
        <CodeCopy
          block
          text={JSON.stringify(
            { mcpServers: { harbour: { command: 'uv', args: ['--directory', backendDir, 'run', 'harbour', 'mcp'] } } },
            null,
            2,
          )}
        />
      </Field>
      <p className="text-xs text-faint">
        Tools: search, get_item, related_items, recent_items, upcoming_reminders, create_note, save_recipe, save_web_page, save_file, append_to_note,
        update_item, tag_item, add_reminder, list_notebooks, list_tags.
        {authRequired ? ' HTTP clients must send your access token as a bearer token.' : ''}
      </p>
    </Card>
  )
}
