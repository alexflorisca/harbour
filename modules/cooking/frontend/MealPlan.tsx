import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import clsx from 'clsx'
import { addDays, format, isPast, isToday, parseISO } from 'date-fns'
import { ChefHat, ChevronLeft, ChevronRight, Plus, Search, ShoppingCart, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { openInside } from '@/lib/openLink'
import { toast } from 'sonner'
import type { ListItem } from '@/api/types'
import Loading from '@/components/Loading'
import { PlaceholderRows } from '@/components/Placeholder'
import { useScrolledHairline } from '@/lib/scrolled'
import { api, type MealEntry } from './api'
import CookingTabs from './CookingTabs'
import PageHeader, { HeaderButton } from '@/components/PageHeader'
import Sheet from '@/components/Sheet'
import Stepper from '@/components/Stepper'
import SheetHeader from '@/components/SheetHeader'
import { plural } from '@/lib/format'
import { showError } from '@/lib/showError'
import { sayDone } from '@/lib/undo'
import { row } from '@/lib/rows'

const iso = (d: Date) => format(d, 'yyyy-MM-dd')

export default function MealPlanPage() {
  const { hairline, onScroll } = useScrolledHairline()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const [week, setWeek] = useState<string | undefined>(undefined)
  const openRecipe = (id: string) => openInside(`/?item=${id}`, true)
  const plan = useQuery({ queryKey: ['meal-plan', week], queryFn: () => api.mealPlan(week) })
  const [picking, setPicking] = useState<string | null>(null)
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ['meal-plan'] })
    // The shopping list follows the plan once it has been made.
    void qc.invalidateQueries({ queryKey: ['tasks'] })
  }

  const start = plan.data ? parseISO(plan.data.start) : null
  const days = start ? Array.from({ length: 7 }, (_, i) => addDays(start, i)) : []
  const byDay = useMemo(() => {
    const out: Record<string, MealEntry[]> = {}
    for (const e of plan.data?.entries ?? []) (out[e.day] ??= []).push(e)
    return out
  }, [plan.data])

  const gone = (d: Date) => isPast(d) && !isToday(d)
  const earlier = days.filter(gone)
  const [showGone, setShowGone] = useState(false)
  // Only in the week under way: a week looked back on is all days gone by.
  const folded = !showGone && earlier.length > 0 && earlier.length < days.length

  // In the week under way, the shopping list covers today on: meals already eaten were shopped for.
  const from = days.find((d) => isToday(d)) ?? days[0]
  const toShopFor = (plan.data?.entries ?? []).filter((e) => from && e.day >= iso(from))
  const shopping = useMutation({
    mutationFn: () => api.shoppingList(iso(from!), days.length - days.indexOf(from!)),
    onSuccess: ({ added, note }) => {
      for (const key of ['tasks', 'stats']) void qc.invalidateQueries({ queryKey: [key] })
      navigate('/shopping')
      if (note)
        toast('Things you added yourself are still in your earlier list', {
          description: 'Others can see this one, so they weren’t moved.',
          action: { label: 'Open', onClick: () => navigate(`/?item=${note}`) },
          duration: 20_000,
        })
      else toast(added ? `Added ${plural(added, 'thing')} for these meals` : 'Everything for these meals is already on the list')
    },
    onError: showError,
  })

  const add = async (day: string, itemId: string) => {
    setPicking(null)
    try {
      await api.addMeal(day, itemId)
      refresh()
    } catch (e) {
      showError(e)
    }
  }

  return (
    <main className="flex min-w-0 flex-1 flex-col bg-bg">
      <PageHeader
        title="Meal plan"
        icon={ChefHat}
        ground="bg"
        hairline={hairline}
        actions={
          <HeaderButton
            icon={ShoppingCart}
            label="Add to shopping list"
            title="Put what these meals need on the shopping list"
            compact
            busy={shopping.isPending}
            disabled={!toShopFor.length || shopping.isPending}
            onClick={() => shopping.mutate()}
          />
        }
      >
        <CookingTabs current="meals" />
        <div className="flex items-center gap-1">
          <button
            aria-label="Previous week"
            onClick={() => start && setWeek(iso(addDays(start, -7)))}
            className="press grid size-8 place-items-center rounded-full text-muted hover:bg-raised hover:text-ink"
          >
            <ChevronLeft size={16} />
          </button>
          <button
            onClick={() => setWeek(undefined)}
            className="press rounded-full px-2.5 py-1 text-sm font-medium whitespace-nowrap hover:bg-raised"
          >
            {start ? `${format(start, 'd MMM')} – ${format(addDays(start, 6), 'd MMM')}` : '…'}
          </button>
          <button
            aria-label="Next week"
            onClick={() => start && setWeek(iso(addDays(start, 7)))}
            className="press grid size-8 place-items-center rounded-full text-muted hover:bg-raised hover:text-ink"
          >
            <ChevronRight size={16} />
          </button>
        </div>
      </PageHeader>

      <div
        className="min-h-0 flex-1 animate-fade overflow-y-auto px-4 py-4 pb-[calc(6rem+env(safe-area-inset-bottom))] md:px-6 md:pb-4"
        onScroll={onScroll}
      >
        <Loading query={plan} what="your meal plan" rows={5} />
        {folded && (
          <button
            onClick={() => setShowGone(true)}
            className="press mb-3 flex items-center gap-1 px-1 py-1 text-sm text-muted hover:text-ink sm:hidden"
          >
            {earlier.length === 1 ? 'Yesterday' : `Earlier this week`} <ChevronRight size={14} />
          </button>
        )}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {days.map((d) => {
            const day = iso(d)
            const meals = byDay[day] ?? []
            return (
              <section
                key={day}
                className={clsx(
                  'rounded-2xl bg-panel p-3 shadow-card',
                  isToday(d) && 'ring-1 ring-accent/40',
                  // Days gone by stay usable, to note what was eaten, but step back so the days ahead stand out.
                  // On a phone they wait behind a line, so today is at the top.
                  gone(d) && 'opacity-60 transition-opacity hover:opacity-100 focus-within:opacity-100',
                  gone(d) && folded && 'max-sm:hidden',
                )}
              >
                <div className="flex min-h-8 items-center gap-2 pl-1">
                  <h2 className="text-sm font-semibold">{format(d, 'EEEE')}</h2>
                  <span className="text-xs text-faint">{format(d, 'd MMM')}</span>
                  {isToday(d) && <span className="text-xs font-medium text-accent">Today</span>}
                  <button
                    {...row()}
                    onClick={() => setPicking(day)}
                    aria-label={`Add a recipe for ${format(d, 'EEEE')}`}
                    title="Add a recipe"
                    className="press tap relative ml-auto flex h-8 items-center gap-1 rounded-full px-2 text-xs font-medium text-muted hover:bg-raised hover:text-ink"
                  >
                    <Plus size={15} /> {!meals.length && 'Add'}
                  </button>
                </div>
                {meals.length > 0 && (
                  <ul className="mt-2 space-y-2">
                    {meals.map((m) => (
                      <Meal key={m.id} meal={m} onChange={refresh} onOpen={() => openRecipe(m.item_id)} />
                    ))}
                  </ul>
                )}
              </section>
            )
          })}
        </div>
      </div>
      {picking && <RecipePicker day={parseISO(picking)} onPick={(id) => add(picking, id)} onClose={() => setPicking(null)} />}
    </main>
  )
}

function Meal({ meal, onChange, onOpen }: { meal: MealEntry; onChange: () => void; onOpen: () => void }) {
  // Taps change the shown servings at once and are sent after a pause, so quick taps all count.
  const [picked, setPicked] = useState<number | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])
  const scale = picked ?? meal.scale
  const servings = meal.servings ? Math.max(1, Math.round(meal.servings * scale)) : null
  const set = (next: number) => {
    setPicked(next)
    clearTimeout(timer.current)
    timer.current = setTimeout(async () => {
      try {
        await api.updateMeal(meal.id, { scale: next })
        onChange()
      } catch (e) {
        toast.error('Couldn’t change the servings', { description: (e as Error).message })
        setPicked(null)
      }
    }, 400)
  }
  const step = (delta: number) => {
    if (meal.servings && servings) set(Math.max(1, servings + delta) / meal.servings)
    else set(Math.max(0.5, scale + delta * 0.5))
  }
  return (
    <li className="flex items-center gap-3 rounded-xl bg-raised/60 p-2">
      {meal.image ? (
        <img src={meal.image} alt="" className="size-14 shrink-0 rounded-lg object-cover" />
      ) : (
        <div className="grid size-14 shrink-0 place-items-center rounded-lg bg-raised text-faint">
          <ChefHat size={18} />
        </div>
      )}
      <div className="min-w-0 flex-1">
        <button {...row()} onClick={onOpen} className="line-clamp-2 w-full text-left text-sm font-medium hover:underline">
          {meal.title}
        </button>
        <div className="mt-1 text-xs text-muted">
          <Stepper of="servings" onStep={step}>
            <span className="whitespace-nowrap tabular-nums">{servings ? `${servings} servings` : `×${scale}`}</span>
          </Stepper>
        </div>
      </div>
      <button
        aria-label={`Remove ${meal.title}`}
        onClick={async () => {
          try {
            await api.removeMeal(meal.id)
            onChange()
            sayDone(
              `Took ${meal.title} off ${format(parseISO(meal.day), 'EEEE')}`,
              () => api.addMeal(meal.day, meal.item_id, scale),
              onChange,
            )
          } catch (e) {
            toast.error('Couldn’t remove the meal', { description: (e as Error).message })
          }
        }}
        className="grid size-8 shrink-0 place-items-center rounded-full text-faint hover:bg-raised hover:text-ink"
      >
        <X size={15} />
      </button>
    </li>
  )
}

/** The most rows the server gives at once. */
const PAGE = 200

/** Every recipe, a page at a time. */
export async function everyRecipe() {
  const items: ListItem[] = []
  for (;;) {
    const page = await api.list({ tag: 'recipe', limit: PAGE, offset: items.length, sort: 'title' })
    items.push(...page.items)
    if (page.items.length < PAGE) return { items }
  }
}

function RecipePicker({ day, onPick, onClose }: { day: Date; onPick: (itemId: string) => void; onClose: () => void }) {
  const [filter, setFilter] = useState('')
  const list = useQuery({ queryKey: ['items', 'recipes-all'], queryFn: everyRecipe })
  const shown = (list.data?.items ?? []).filter((i) => i.title.toLowerCase().includes(filter.trim().toLowerCase()))
  return (
    <Sheet label="Add a recipe" onClose={onClose} bare>
      <div className="border-b border-line px-5 pt-1 pb-3 md:pt-4">
        <SheetHeader title={`Add a recipe for ${format(day, 'EEEE d MMM')}`} onClose={onClose} />
      </div>
      <label className="mx-4 mt-3 flex items-center gap-2 rounded-lg bg-raised px-3 py-2">
        <Search size={14} className="text-faint" />
        <input
          autoFocus
          data-list-search
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          enterKeyHint="search"
          placeholder="Find a recipe"
          className="min-w-0 flex-1 bg-transparent text-sm outline-none"
        />
      </label>
      <ul className="min-h-0 flex-1 overflow-y-auto p-2">
        {list.isLoading && (
          <li>
            <PlaceholderRows rows={4} lines={1} className="px-2" />
          </li>
        )}
        {shown.map((r) => (
          <li key={r.id}>
            <button
              {...row()}
              onClick={() => onPick(r.id)}
              className="flex w-full items-center gap-2 rounded-lg px-3 py-2.5 text-left text-sm hover:bg-raised"
            >
              <ChefHat size={14} className="shrink-0 text-faint" />
              <span className="truncate">{r.title || 'Untitled recipe'}</span>
            </button>
          </li>
        ))}
        {list.isError && !list.data && (
          <li className="p-4 text-center text-sm text-muted">Couldn’t load your recipes. {list.error.message}</li>
        )}
        {list.data && !shown.length && (
          <li className="p-4 text-center text-sm text-muted">{filter.trim() ? `Nothing matches “${filter.trim()}”` : 'No recipes yet'}</li>
        )}
      </ul>
    </Sheet>
  )
}
