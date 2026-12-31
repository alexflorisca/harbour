import { App } from '@capacitor/app'
import { Capacitor, registerPlugin, type PermissionState } from '@capacitor/core'
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useEffect } from 'react'
import { toast } from 'sonner'
import { api, ApiError, type PhoneContact } from '../api'
import { showError } from './showError'

interface PhoneContactsPlugin {
  device(): Promise<{ id: string; name: string }>
  read(): Promise<{ people: PhoneContact[] }>
  openSettings(): Promise<void>
  checkPermissions(): Promise<{ contacts: PermissionState }>
  requestPermissions(): Promise<{ contacts: PermissionState }>
}

const PhoneContacts = registerPlugin<PhoneContactsPlugin>('PhoneContacts')

/** True in an Android app new enough to read the phone's contacts. */
export const canReadContacts = () => Capacitor.isPluginAvailable('PhoneContacts')

/** The app's page in Android's settings, for when Android won't show its question again. */
export const openAppSettings = () => PhoneContacts.openSettings()

/** How long between looks at the phone's contacts while Harbour is in use. */
const EVERY = 10 * 60_000

const STATUS = ['contacts', 'status']

/** This phone, and whether Android lets Harbour read its contacts. Null anywhere else. */
export function useThisPhone() {
  return useQuery({
    queryKey: ['this-phone'],
    queryFn: async () => {
      const [device, { contacts }] = await Promise.all([PhoneContacts.device(), PhoneContacts.checkPermissions()])
      return { ...device, allowed: contacts === 'granted' }
    },
    enabled: canReadContacts(),
    networkMode: 'always',
  }).data
}

async function versionOf(people: PhoneContact[]): Promise<string> {
  const hash = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(people)))
  return Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, '0')).join('')
}

/** Shows this phone's contacts in Harbour, after Android's own question. False when the answer was no. */
async function show(): Promise<boolean> {
  const before = (await PhoneContacts.checkPermissions()).contacts
  const { contacts } = before === 'granted' ? { contacts: before } : await PhoneContacts.requestPermissions()
  if (contacts !== 'granted') {
    // After two noes Android stops asking, and only its settings can change it.
    if (before === 'denied') {
      toast('Turn on Contacts under Permissions, then try again')
      await openAppSettings()
    }
    return false
  }
  const [device, { people }] = await Promise.all([PhoneContacts.device(), PhoneContacts.read()])
  await api.sendPhoneContacts(device.id, { name: device.name, version: await versionOf(people), people, asked: true })
  return true
}

/** Sends this phone's contacts again if they've changed, once they have been asked for. */
export async function refreshPhoneContacts(qc: QueryClient): Promise<void> {
  if ((await PhoneContacts.checkPermissions()).contacts !== 'granted') return
  const { id, name } = await PhoneContacts.device()
  const kept = (await api.contactsStatus()).phones.find((p) => p.device === id)
  if (!kept) return
  const { people } = await PhoneContacts.read()
  const version = await versionOf(people)
  if (version === kept.version) return
  try {
    await api.sendPhoneContacts(id, { name, version, people, asked: false })
  } catch (e) {
    // Turned off from another device meanwhile.
    if (!(e instanceof ApiError && e.status === 409)) throw e
  }
  await qc.invalidateQueries({ queryKey: ['contacts'] })
}

/** Keeps Harbour's copy of this phone's contacts up to date, on opening the app and on coming back to it. */
export function usePhoneContacts() {
  const qc = useQueryClient()
  useEffect(() => {
    if (!canReadContacts()) return
    let last = 0
    const look = () => {
      // The answer may have been changed in Android's settings.
      void qc.invalidateQueries({ queryKey: ['this-phone'] })
      if (Date.now() - last < EVERY) return
      last = Date.now()
      // With no connection, or the server away, the next look will do.
      refreshPhoneContacts(qc).catch(() => (last = 0))
    }
    look()
    const listener = App.addListener('resume', look)
    return () => void listener.then((l) => l.remove())
  }, [qc])
}

/** Turns this phone's contacts on, and any phone's off. */
export function usePhoneContactsSwitch() {
  const qc = useQueryClient()
  const done = () => Promise.all([qc.invalidateQueries({ queryKey: ['contacts'] }), qc.invalidateQueries({ queryKey: ['this-phone'] })])
  const on = useMutation({ mutationFn: show, onSuccess: done, onError: showError })
  const off = useMutation({ mutationFn: api.removePhoneContacts, onSuccess: done, onError: showError })
  return { on, off }
}

export const useShownPhones = () => useQuery({ queryKey: STATUS, queryFn: api.contactsStatus }).data?.phones
