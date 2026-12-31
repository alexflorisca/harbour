import { App } from '@capacitor/app'
import { Capacitor, registerPlugin } from '@capacitor/core'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { toast } from 'sonner'
import { openAppSettings } from './phoneContacts'
import { showError } from './showError'

export interface RecordingsStatus {
  /** Android 12 and later, where recorder apps share a Recordings folder. */
  supported: boolean
  on: boolean
  allowed: boolean
  sent: number
  waiting: number
  /** Made before this was turned on, and not asked for. */
  older: number
  /** Why the last one didn't go, for the person to read. */
  problem?: string | null
}

interface RecordingsPlugin {
  status(): Promise<RecordingsStatus>
  turnOn(): Promise<RecordingsStatus>
  turnOff(): Promise<RecordingsStatus>
  sendOlder(): Promise<RecordingsStatus>
}

const Recordings = registerPlugin<RecordingsPlugin>('Recordings')

/** True in an Android app new enough to send the phone's recordings. */
export const canSendRecordings = () => Capacitor.isPluginAvailable('Recordings')

const STATUS = ['phone-recordings']

/** How sending this phone's recordings is going. Undefined anywhere but in the Android app. */
export function usePhoneRecordings() {
  const qc = useQueryClient()
  useEffect(() => {
    if (!canSendRecordings()) return
    // Something may have been recorded meanwhile, or the permission changed in Android's settings.
    const listener = App.addListener('resume', () => void qc.invalidateQueries({ queryKey: STATUS }))
    return () => void listener.then((l) => l.remove())
  }, [qc])
  return useQuery({
    queryKey: STATUS,
    queryFn: () => Recordings.status(),
    enabled: canSendRecordings(),
    networkMode: 'always',
    refetchInterval: (q) => (q.state.data?.on && q.state.data.waiting ? 3000 : false),
  }).data
}

async function turnOn(): Promise<RecordingsStatus> {
  const status = await Recordings.turnOn()
  if (!status.allowed) {
    // After two noes Android stops asking, and only its settings can change it.
    toast('Harbour needs to be allowed to read music and audio', {
      action: { label: 'Open settings', onClick: () => void openAppSettings() },
    })
  }
  return status
}

export function usePhoneRecordingsSwitch() {
  const qc = useQueryClient()
  const options = {
    networkMode: 'always' as const,
    onSuccess: (status: RecordingsStatus) => qc.setQueryData(STATUS, status),
    onError: showError,
  }
  return {
    on: useMutation({ mutationFn: turnOn, ...options }),
    off: useMutation({ mutationFn: () => Recordings.turnOff(), ...options }),
    older: useMutation({ mutationFn: () => Recordings.sendOlder(), ...options }),
  }
}
