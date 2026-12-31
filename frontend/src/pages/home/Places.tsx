import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../../api'
import { useSidebarLayout } from '../../lib/sidebar'
import { useModules } from '../../modules'
import { placeRows } from './rows'
import { row } from '../../lib/rows'

/** The ways on from Home. */
export function Places() {
  const { links } = useModules()
  const layout = useSidebarLayout()
  const caps = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false }).data

  return (
    <nav aria-label="Places" className="space-y-7">
      {placeRows(links, caps, layout).map(({ name, places }) => (
        <section key={name} aria-label={name}>
          <h2 className="mb-3 text-sm text-muted">{name}</h2>
          <div className="-mx-2 grid grid-cols-4 gap-y-6">
            {places.map(({ icon: Icon, label, to }) => (
              <Link
                key={label}
                {...row()}
                to={to}
                data-place={to}
                className="group press flex min-w-0 flex-col items-center gap-2.5 text-[0.8125rem] text-muted hover:text-ink"
              >
                <span className="grid size-15 place-items-center rounded-[1.25rem] bg-panel text-accent shadow-card transition group-hover:shadow-lift">
                  <Icon size={25} strokeWidth={1.75} />
                </span>
                <span className="max-w-full truncate">{label}</span>
              </Link>
            ))}
          </div>
        </section>
      ))}
    </nav>
  )
}
