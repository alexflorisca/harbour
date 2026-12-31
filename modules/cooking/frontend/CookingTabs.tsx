import { useQuery } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import Tabs from '@/components/Tabs'
import { api } from './api'

const NAMES = { recipes: 'Recipes', meals: 'Meal plan', shopping: 'Shopping list' }

/** The parts of Cooking, which are pages of their own. */
export default function CookingTabs({ current }: { current: keyof typeof NAMES }) {
  const navigate = useNavigate()
  const notebook = useQuery({ queryKey: ['capabilities'], queryFn: api.capabilities, retry: false }).data?.recipes_notebook
  return (
    <div className="md:max-w-sm">
      <Tabs
        label="Cooking"
        current={current}
        tabs={[
          // The notebook is made with the first recipe.
          ...(notebook
            ? [{ key: 'recipes' as const, label: NAMES.recipes, go: () => navigate(`/?${new URLSearchParams({ notebook })}`) }]
            : []),
          { key: 'meals', label: NAMES.meals, go: () => navigate('/meals') },
          { key: 'shopping', label: NAMES.shopping, go: () => navigate('/shopping') },
        ]}
      />
    </div>
  )
}
