import { EyeOff } from 'lucide-react'
import { useNavigate, useParams } from 'react-router-dom'
import { useAbout } from '../components/AboutSheet'
import { entityIcon, entityName } from '../components/EntityChip'
import PageHeader, { HeaderButton } from '../components/PageHeader'
import { useScrolledHairline } from '../lib/scrolled'

/** Everything about one person, place or thing. Reached from chips, not the sidebar. */
export default function AboutPage() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const { hairline, onScroll } = useScrolledHairline()
  const { about: e, detail, body, hide } = useAbout(id, () => navigate(-1))
  return (
    <main className="flex min-w-0 flex-1 flex-col bg-panel">
      <PageHeader
        title={e ? entityName(e) : 'About'}
        icon={e && entityIcon[e.kind]}
        hairline={hairline}
        actions={
          e && (
            <HeaderButton
              icon={EyeOff}
              label={e.hidden ? 'Show again' : 'Not useful'}
              title={e.hidden ? 'Show this as a connection again' : 'Stop showing this as a connection'}
              onClick={hide}
              compact
            />
          )
        }
      />
      <div className="flex-1 animate-fade overflow-y-auto" onScroll={onScroll}>
        <div className="mx-auto max-w-3xl px-4 pb-[calc(6rem+env(safe-area-inset-bottom))] md:pt-4 md:pb-8">
          <p className="mb-6 text-sm text-muted">{detail}</p>
          {body}
        </div>
      </div>
    </main>
  )
}
