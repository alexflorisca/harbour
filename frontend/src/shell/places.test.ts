// @vitest-environment happy-dom
import { expect, it, vi } from 'vitest'
import type { Capabilities } from '../api'
import { modules } from '../modules'
import { placesToGo } from './places'

const places = (caps: Partial<Capabilities>, on = modules) =>
  placesToGo({ nav: { go: vi.fn() }, caps: caps as Capabilities, modules: on, goTo: vi.fn(), openSettings: vi.fn() })

it('gives every place a letter of its own', () => {
  const letters = places({ ask: 'local', gdrive_connected: true }).map((p) => p.key)
  expect(new Set(letters).size).toBe(letters.length)
  expect(letters.every((k) => /^[a-z]$/.test(k) && k !== 'g')).toBe(true)
})

it('gives every module in the sidebar a letter, and none to one that is turned off', () => {
  for (const m of modules.filter((m) => m.links?.length)) expect(m.links![0].key, m.name).toBeTruthy()
  const labels = places({}, modules.filter((m) => m.name !== 'finance')).map((p) => p.label)
  expect(labels).not.toContain('Money')
  expect(labels).not.toContain('Ask')
})
