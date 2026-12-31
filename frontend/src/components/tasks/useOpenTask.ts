import { useSearchParams } from 'react-router-dom'
import { openInside } from '../../lib/openLink'

/** Which task is open over the page, and opening another. */
export function useOpenTask() {
  const [params] = useSearchParams()
  return {
    id: params.get('task'),
    open: (id: string) => openInside(`/tasks?${new URLSearchParams({ task: id })}`),
  }
}
