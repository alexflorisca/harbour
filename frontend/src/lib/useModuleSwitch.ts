import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { api, type Capabilities } from '../api'

/** Turns a module on or off, for Settings and the welcome. */
export function useModuleSwitch() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ name, on }: { name: string; on: boolean }) => api.setModuleOn(name, on),
    onMutate: ({ name, on }) => {
      // Shown at once: the switch, and the sidebar and Home with it.
      qc.setQueryData<Capabilities>(
        ['capabilities'],
        (c) => c && { ...c, modules_off: on ? c.modules_off.filter((n) => n !== name) : [...c.modules_off, name] },
      )
    },
    onSuccess: ({ modules_off }) => {
      qc.setQueryData<Capabilities>(['capabilities'], (c) => c && { ...c, modules_off })
      qc.invalidateQueries({ queryKey: ['brief'] })
    },
    onError: (e) => {
      qc.invalidateQueries({ queryKey: ['capabilities'] })
      toast.error('Couldn’t change that', { description: (e as Error).message })
    },
  })
}
