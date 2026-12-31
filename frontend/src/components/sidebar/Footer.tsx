import { useQuery } from '@tanstack/react-query'
import { Settings, Trash2, WandSparkles } from 'lucide-react'
import { api } from '../../api'
import { useIdle } from '../../lib/useIdle'
import { AccountRow } from './AccountRow'
import { JobsNotice } from './JobsNotice'
import { NavItem } from './parts'
import { useRefreshAsJobsFinish } from './useRefreshAsJobsFinish'
import { useSidebarState } from './useSidebar'

/** What there is to tidy up. These only fill a badge and take the server a while to work out, so they're
 *  fetched once the list is on screen. */
function useTidyCounts() {
  const idle = useIdle()
  const background = { staleTime: 5 * 60_000, enabled: idle }
  const duplicates = useQuery({ queryKey: ['duplicates'], queryFn: api.duplicates, ...background })
  const unfiled = useQuery({ queryKey: ['unfiled'], queryFn: api.unfiled, ...background })
  const groups = useQuery({ queryKey: ['unfiled', 'groups'], queryFn: api.suggestedNotebooks, ...background })
  return { duplicates: duplicates.data?.length ?? 0, filing: (unfiled.data?.length ?? 0) + (groups.data?.length ?? 0) }
}

/** Background work, tidying up, the trash, settings and the account, always in view under the entries. */
export function Footer() {
  const { stats, caps, pathname, navigate, isView, select } = useSidebarState()
  const pending = stats?.jobs_pending ?? 0
  useRefreshAsJobsFinish(pending)
  const { duplicates, filing } = useTidyCounts()
  return (
    <div className="space-y-px border-t border-line p-2">
      <JobsNotice pending={pending} failed={stats?.jobs_failed ?? 0} />
      {filing + duplicates > 0 && (
        <NavItem
          icon={<WandSparkles size={16} />}
          label="Tidy up"
          count={filing + duplicates}
          active={pathname === '/tidy' || pathname === '/duplicates'}
          onClick={() => navigate(filing ? '/tidy' : '/duplicates')}
        />
      )}
      <NavItem icon={<Trash2 size={16} />} label="Trash" active={isView('trash')} onClick={() => select({ view: 'trash' })} />
      <NavItem
        icon={<Settings size={16} />}
        label="Settings"
        active={pathname === '/settings'}
        beside
        onClick={() => navigate('/settings')}
      />
      {caps?.account && <AccountRow account={caps.account} />}
    </div>
  )
}
