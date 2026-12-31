import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { api as app } from '@/api'
import { api } from './api'
import { VERSION } from './changes'
import { catchUp } from './offline'

const LOOK_EVERY_MS = 30_000

/** On every page while the app is in view: hears when an event is added, changed or deleted anywhere, and brings the
 * days and events kept on the device up to date. */
export function Fresh() {
  const qc = useQueryClient()
  const connected = !!useQuery({ queryKey: ['capabilities'], queryFn: app.capabilities }).data?.calendar_connected
  const { data, dataUpdatedAt } = useQuery({
    queryKey: VERSION,
    queryFn: api.version,
    enabled: connected,
    refetchInterval: LOOK_EVERY_MS,
  })
  useEffect(() => {
    if (data) void catchUp(qc, data.version)
  }, [qc, data, dataUpdatedAt])
  return null
}
