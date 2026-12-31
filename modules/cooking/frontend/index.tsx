import { ChefHat } from 'lucide-react'
import { defineModule } from '@/module'
import { api } from './api'
import CookingTabs from './CookingTabs'
import MealPlanPage from './MealPlan'
import { isBlankRecipe, parseRecipe } from './recipe'
import RecipeView from './RecipeView'
import { search } from './search'

const cooking = defineModule({
  name: 'cooking',
  optional: { icon: ChefHat, label: 'Cooking', description: 'Recipes laid out to cook from, and a meal plan for the week.' },
  offline: {
    keep: [['meal-plan']],
    download: (qc) =>
      qc.prefetchQuery({ queryKey: ['meal-plan', undefined], queryFn: () => api.mealPlan(undefined), staleTime: 5 * 60_000 }),
  },
  search,
  pages: [{ path: '/meals', element: <MealPlanPage />, name: 'Meal plan' }],
  links: [{ icon: ChefHat, label: 'Cooking', key: 'k', notebook: 'recipes_notebook', alsoOn: ['/meals'], position: 20, home: { row: 'Life', position: 10 }, group: 'Life' }],
  newKinds: [{ icon: ChefHat, label: 'New recipe', noun: 'recipe', make: api.newRecipe, notebook: 'recipes_notebook' }],
  itemLayouts: [
    {
      tag: 'recipe',
      parse: parseRecipe,
      isBlank: isBlankRecipe,
      View: RecipeView,
      icon: ChefHat,
      doneLabel: 'Done editing: show the recipe',
    },
  ],
  itemActions: (item, { layOut }) =>
    item.kind === 'note' && item.source === 'web' && !item.tags.includes('recipe')
      ? [
          {
            icon: <ChefHat size={15} />,
            label: 'Lay out as a recipe',
            onClick: () => layOut(api.makeRecipe(item.id), 'Reading the recipe…', 'Laid out as a recipe'),
          },
        ]
      : [],
  listHeaders: [
    {
      notebook: 'recipes_notebook',
      title: 'Recipes',
      Header: () => <CookingTabs current="recipes" />,
      photos: true,
    },
  ],
  shoppingIn: { title: 'Shopping list', icon: ChefHat, Header: () => <CookingTabs current="shopping" /> },
  homeLine: ({ meals: [meal] }) => (meal ? { text: meal.title, rest: ' for dinner', to: `/?item=${meal.item_id}` } : null),
  clipLabel: (saved) => (saved.recipe ? 'Saved as a recipe' : null),
})

export default cooking
