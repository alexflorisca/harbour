import { request, type FullConfig } from '@playwright/test'

/** The library is new, so it would open with the welcome over every page. welcome.spec.ts asks for it. */
export default async function skipWelcome(config: FullConfig) {
  const server = await request.newContext({ baseURL: config.projects[0].use.baseURL })
  await server.post('/api/settings/welcomed')
  await server.dispose()
}
