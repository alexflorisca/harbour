import { Box, Building2, MapPin, User } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { openInside } from '../lib/openLink'
import type { Entity, EntityKind } from '../api'

export const entityIcon: Record<EntityKind, typeof User> = { person: User, org: Building2, place: MapPin, thing: Box }

export const entityLabel: Record<EntityKind, string> = { person: 'Person', org: 'Organisation', place: 'Place', thing: 'Thing' }

export function entityName(e: Pick<Entity, 'name' | 'label'>): string {
  return e.label ? `${e.name} · ${e.label}` : e.name
}

/** A person, place or thing; opens what gathers everything about it. */
export default function EntityChip({ entity }: { entity: Pick<Entity, 'id' | 'name' | 'kind' | 'label'> }) {
  const navigate = useNavigate()
  const Icon = entityIcon[entity.kind] ?? Box
  return (
    <button
      onClick={(e) => {
        e.stopPropagation()
        if (!openInside(`/about/${entity.id}`)) navigate(`/about/${entity.id}`)
      }}
      className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2 py-0.5 text-xs text-accent hover:opacity-80"
      title={`Everything about ${entityName(entity)}`}
    >
      <Icon size={11} className="shrink-0" />
      <span className="truncate">
        {entity.name}
        {entity.label && <span className="opacity-70"> · {entity.label}</span>}
      </span>
    </button>
  )
}
