import type { QueryClient, QueryKey } from '@tanstack/react-query'

/** The most recently loaded data among queries whose key passes, such as yesterday's page while today's loads. */
export function newest<T>(qc: QueryClient, which: (key: QueryKey) => boolean): T | undefined {
  return qc
    .getQueryCache()
    .findAll({ predicate: (q) => which(q.queryKey) && q.state.data !== undefined })
    .sort((a, b) => b.state.dataUpdatedAt - a.state.dataUpdatedAt)[0]?.state.data as T | undefined
}
