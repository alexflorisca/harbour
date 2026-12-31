import { useQuery } from '@tanstack/react-query'
import { Database, Keyboard, LayoutGrid, Palette, Plug, Settings as SettingsIcon, Upload, Users } from 'lucide-react'
import { useEffect } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { toast } from 'sonner'
import { api } from '../api'
import { WELCOME } from '../components/welcome/address'
import PageHeader from '../components/PageHeader'
import Tabs from '../components/Tabs'
import { useScrolledHairline } from '../lib/scrolled'
import { useIsMobile } from '../lib/useIsMobile'
import { canNotify } from '../lib/notify'
import { canChangeServer } from '../lib/serverAddress'
import { AiCard } from './settings/Ai'
import { AutoTagsCard } from './settings/AutoTags'
import { Gmail } from './settings/google/Gmail'
import { Google } from './settings/google/Google'
import { Mailboxes } from './settings/mailboxes/Mailboxes'
import { Invites } from './settings/Invites'
import { Raycast } from './settings/Raycast'
import { UnitsCard } from './settings/Units'
import { SidebarCard } from './settings/Sidebar'
import { CalendarFeed } from './settings/CalendarFeed'
import { AgentAccess } from './settings/AgentAccess'
import { ClaudeApp } from './settings/ClaudeApp'
import { ThemePicker, Appearance } from './settings/Appearance'
import { ExportAll, SystemStatus } from './settings/Data'
import { Notifications, ServerAddress } from './settings/Device'
import { EmailIn, WebClipper } from './settings/Import'
import { Modules } from './settings/Modules'
import { MoveIn } from './settings/MoveIn'
import { PhoneContacts } from './settings/PhoneContacts'
import { PhoneRecordings } from './settings/PhoneRecordings'
import { ShortcutsCard } from './settings/Shortcuts'

const TABS = [
  { id: 'appearance', label: 'Appearance', icon: <Palette size={15} /> },
  { id: 'keyboard', label: 'Keyboard', icon: <Keyboard size={15} /> },
  { id: 'modules', label: 'Modules', icon: <LayoutGrid size={15} /> },
  { id: 'import', label: 'Import', icon: <Upload size={15} /> },
  { id: 'connections', label: 'Connections', icon: <Plug size={15} /> },
  { id: 'data', label: 'Data', icon: <Database size={15} /> },
  { id: 'people', label: 'Invites', icon: <Users size={15} /> },
] as const

type Tab = (typeof TABS)[number]['id']

export default function SettingsPage() {
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities })
  const mobile = useIsMobile()
  const [params, setParams] = useSearchParams()
  const owner = !!caps.data?.account?.owner
  const tabs = TABS.filter((t) => (t.id !== 'people' || owner) && (t.id !== 'keyboard' || !mobile))
  const tab: Tab = tabs.find((t) => t.id === params.get('tab'))?.id ?? 'appearance'
  const { hairline, onScroll } = useScrolledHairline()

  useEffect(() => {
    if (params.get('google') === 'connected' || params.get('google') === 'added') {
      toast.success(params.get('google') === 'added' ? 'Google account added' : 'Google connected')
      setParams({ tab: 'connections' }, { replace: true })
    }
    if (params.get('outlook') === 'added') {
      toast.success('Outlook account connected', { description: 'Harbour reads its mail in the background.' })
      setParams({ tab: 'connections' }, { replace: true })
    }
  }, [params, setParams])

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-bg">
      <PageHeader title="Settings" icon={SettingsIcon} ground="bg" hairline={hairline} />
      <div className="min-h-0 flex-1 overflow-y-auto" onScroll={onScroll}>
        <div className="mx-auto max-w-2xl space-y-6 px-4 pt-2 pb-[calc(2.5rem+env(safe-area-inset-bottom))] md:pt-6 md:pb-10">
          <Tabs
            label="Settings"
            current={tab}
            tabs={tabs.map((t) => ({ key: t.id, label: t.label, icon: t.icon, go: () => setParams({ tab: t.id }, { replace: true }) }))}
          />

          <div key={tab} className="animate-enter space-y-6">
            {tab === 'appearance' && (
              <>
                <ThemePicker />
                <Appearance />
                <UnitsCard />
                <SidebarCard />
                {canNotify && <Notifications />}
              </>
            )}
            {tab === 'keyboard' && <ShortcutsCard />}
            {tab === 'modules' && <Modules off={caps.data?.modules_off} />}
            {tab === 'import' && (
              <>
                <MoveIn />
                <WebClipper />
                <EmailIn mail={caps.data?.mail ?? null} />
              </>
            )}
            {tab === 'connections' && (
              <>
                {canChangeServer && <ServerAddress />}
                <Google caps={caps.data} />
                <Mailboxes />
                <PhoneContacts />
                <PhoneRecordings />
                <AiCard cc={caps.data?.claude_code} />
                <AutoTagsCard />
                {caps.data?.gmail_connected && <Gmail />}
                <CalendarFeed />
                <ClaudeApp />
                <Raycast />
                <AgentAccess
                  mcpUrl={caps.data?.mcp_url ?? ''}
                  backendDir={caps.data?.backend_dir ?? ''}
                  authRequired={!!caps.data?.auth_required}
                />
              </>
            )}
            {tab === 'people' && caps.data?.account && <Invites me={caps.data.account.id} />}
            {tab === 'data' && (
              <>
                <ExportAll />
                <SystemStatus />
                <p className="px-1 text-xs text-faint">
                  New here, or skipped the start?{' '}
                  <Link to={`/home?${WELCOME}`} className="underline hover:text-ink">
                    See the welcome again
                  </Link>
                </p>
                {/* The licence asks that anyone using a Harbour can get its source: a changed copy should link to its own. */}
                <p className="px-1 text-xs text-faint">
                  Harbour is free software under the AGPL.{' '}
                  <a href="https://github.com/alexflorisca/harbour" target="_blank" rel="noreferrer" className="underline hover:text-ink">
                    Get the source
                  </a>
                  {' · '}
                  <a href="https://buymeacoffee.com/alexflorisca" target="_blank" rel="noreferrer" className="underline hover:text-ink">
                    Buy me a coffee
                  </a>
                </p>
              </>
            )}
          </div>
        </div>
      </div>
    </main>
  )
}
