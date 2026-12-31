import type { QueryClient } from '@tanstack/react-query'

/** Shows what was just changed in Drive wherever its files are listed or open. */
export function refreshDrive(qc: QueryClient) {
  for (const key of ['items', 'item', 'stats', 'drive-file', 'drive-name', 'drive-find']) void qc.invalidateQueries({ queryKey: [key] })
}
