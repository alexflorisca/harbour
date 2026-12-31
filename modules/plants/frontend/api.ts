import { form, json, request } from '@/api'
import type { Look } from './drawing/look'

export interface Candidate {
  name: string
  scientific: string
  /** How sure the namer was, 0 to 1. */
  score: number
}

export interface Care {
  /** perenual (the plant database), claude, or basic (a plain houseplant routine, with no source to ask). */
  source: 'perenual' | 'claude' | 'basic'
  summary: string
  water: string
  water_days: number
  light: string
  level: string
  pets: string
  tips: string[]
}

export interface Plant {
  id: string
  name: string
  scientific: string
  quantity: number
  /** What its drawing shows; null for a plant nobody has named yet. */
  look: Look | null
  /** The photo it was added from, shown while its name is in doubt. */
  photo: string | null
  named_by: 'plantnet' | 'claude' | 'you' | null
  /** The best guess was a weak one. */
  unsure: boolean
  /** Other likely plants for its photo. */
  candidates: Candidate[]
  /** Null while it is being looked up. */
  care: Care | null
  water_days: number | null
  last_watered: string | null
  /** When to check it next: the open task's date. */
  next_check: string | null
}

export interface Keys {
  plantnet: boolean
  perenual: boolean
}

export const api = {
  plants: () => request<Plant[]>('/api/plants'),
  addPlant: (photo: File | null, name = '') =>
    request<{ plant: Plant; duplicate: boolean }>('/api/plants', form({ photo: photo ?? undefined, name: name || undefined }), 120_000),
  updatePlant: (id: string, changes: Partial<Pick<Plant, 'name' | 'scientific' | 'quantity'>> & { water_days?: number }) =>
    request<Plant>(`/api/plants/${id}`, json('PATCH', changes)),
  setPhoto: (id: string, photo: File) => request<Plant>(`/api/plants/${id}/photo`, { ...form({ photo }), method: 'PUT' }),
  watered: (id: string) => request<Plant>(`/api/plants/${id}/watered`, { method: 'POST' }),
  refreshCare: (id: string) => request<void>(`/api/plants/${id}/care`, { method: 'POST' }),
  removePlant: (id: string) => request<void>(`/api/plants/${id}`, { method: 'DELETE' }),
  keys: () => request<Keys>('/api/plants/keys'),
  setKeys: (keys: { plantnet?: string; perenual?: string }) => request<Keys>('/api/plants/keys', json('PUT', keys)),
}
