import { useQuery } from '@tanstack/react-query'
import { useModules } from '../../modules'

/** Who's waiting for a reply, from whichever module knows. Nobody, when none does. */
export function useWaiting() {
  const source = useModules().modules.find((m) => m.waiting)?.waiting
  return useQuery({ queryKey: source?.key ?? ['waiting'], queryFn: () => source!.load(), enabled: !!source, retry: false })
}
