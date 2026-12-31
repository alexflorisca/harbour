import { ChefHat } from 'lucide-react'
import { api } from '@/api'
import type { SearchPlace } from '@/module'
import { notebookId } from '@/modules'

const address = (notebook: string, more: Record<string, string>) => `/?${new URLSearchParams({ notebook, ...more })}`

export const search: SearchPlace = {
  id: 'recipes',
  label: 'Recipes',
  icon: ChefHat,
  notes: true,
  on: (page, caps) => {
    const kept = notebookId(caps, 'recipes_notebook')
    return page.pathname === '/meals' || (page.pathname === '/' && !!kept && page.searchParams.get('notebook') === kept)
  },
  find: async (q, { caps, limit, signal }) => {
    const notebook = notebookId(caps, 'recipes_notebook')
    if (!notebook) return []
    const { items } = await api.list({ q: q || undefined, notebook_id: notebook, limit }, signal)
    return items.map((item) => ({
      id: `item:${item.id}`,
      title: item.title,
      item,
      to: address(notebook, { ...(q ? { q } : {}), item: item.id }),
    }))
  },
}
