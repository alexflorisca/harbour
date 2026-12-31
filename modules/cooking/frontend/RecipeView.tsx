import clsx from 'clsx'
import Tabs from '@/components/Tabs'
import { AArrowDown, AArrowUp, ChefHat, Pencil, RotateCcw, X } from 'lucide-react'
import { useRef, useState } from 'react'
import type { Item } from '@/api'
import { type RecipeDoc } from './recipe'
import { baseServings } from './scale'
import { PlanButton } from './recipe/PlanButton'
import { Servings } from './recipe/Servings'
import { Measured, SectionTitle, GroupTitle, IconButton } from './recipe/parts'
import { useStored, useWakeLock } from './recipe/stored'
import { FactChips, FactsLine, SourceLink } from './recipe/facts'
import { Ingredients, Step } from './recipe/steps'
import { useEscape } from '@/lib/useKeydown'

const SIZES = [16, 18, 21, 24]

interface Ticks {
  ingredients: string[]
  steps: string[]
}

/** A recipe laid out for cooking from: big type, ingredients and steps to tick off, and on a wide screen
 *  (a tablet, or a phone on its side) ingredients beside the method, each scrolling on its own. */
export default function RecipeView({ item, data: recipe, onEdit }: { item: Item; data: RecipeDoc; onEdit: () => void }) {
  const [cooking, setCooking] = useState(false)
  const [tab, setTab] = useState<'ingredients' | 'method'>('ingredients')
  const body = useRef<HTMLDivElement>(null)
  const [size, setSize] = useStored('recipe:size', 1)
  const [ticks, setTicks] = useStored<Ticks>(`recipe:ticks:${item.id}`, { ingredients: [], steps: [] })
  const stepRefs = useRef(new Map<string, HTMLElement>())
  const base = baseServings(recipe.facts)
  const [scale, setScale] = useStored(`recipe:scale:${item.id}`, 1)
  // How many it serves is beside the ingredients, where it can be changed.
  const facts = base ? recipe.facts.filter((f) => !/^(serves|makes)$/i.test(f.label)) : recipe.facts
  useWakeLock(cooking)

  useEscape(() => setCooking(false), cooking)

  const stepKeys = recipe.steps.flatMap((g, gi) => g.items.map((_, i) => `${gi}-${i}`))
  const current = stepKeys.find((k) => !ticks.steps.includes(k))

  const toggle = (kind: keyof Ticks, key: string) => {
    const on = ticks[kind].includes(key)
    const next = { ...ticks, [kind]: on ? ticks[kind].filter((k) => k !== key) : [...ticks[kind], key] }
    setTicks(next)
    if (kind === 'steps' && !on) {
      const following = stepKeys.find((k) => !next.steps.includes(k))
      if (following) stepRefs.current.get(following)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }
  }
  const ticked = ticks.ingredients.length + ticks.steps.length > 0
  const fontSize = SIZES[Math.min(size + (cooking ? 1 : 0), SIZES.length - 1)]

  const sizeButtons = (
    <div className="flex items-center rounded-full bg-raised">
      <IconButton label="Smaller text" onClick={() => setSize(Math.max(0, size - 1))} disabled={size === 0}>
        <AArrowDown size={18} />
      </IconButton>
      <IconButton label="Larger text" onClick={() => setSize(Math.min(SIZES.length - 2, size + 1))} disabled={size >= SIZES.length - 2}>
        <AArrowUp size={18} />
      </IconButton>
    </div>
  )

  return (
    <div
      className={clsx(
        '@container',
        cooking
          ? 'fixed inset-0 z-50 animate-fade bg-bg pt-[env(safe-area-inset-top)] pr-[env(safe-area-inset-right)] pb-[env(safe-area-inset-bottom)] pl-[env(safe-area-inset-left)]'
          : 'h-full',
      )}
      style={{ fontSize }}
    >
      <div className="flex h-full flex-col">
        {cooking && (
          <div className="flex shrink-0 items-center gap-2 border-b border-line px-3 py-2">
            <ChefHat size={18} className="shrink-0 text-accent" />
            <span className="min-w-0 flex-1 truncate text-[0.85em] font-semibold">{item.title}</span>
            {ticked && (
              <IconButton label="Untick everything" onClick={() => setTicks({ ingredients: [], steps: [] })}>
                <RotateCcw size={18} />
              </IconButton>
            )}
            {sizeButtons}
            <IconButton label="Stop cooking" onClick={() => setCooking(false)}>
              <X size={20} />
            </IconButton>
          </div>
        )}
        {cooking && (
          <div className="shrink-0 border-b border-line p-1.5 @3xl:hidden">
            <Tabs
              label="Show"
              large
              current={tab}
              tabs={(['ingredients', 'method'] as const).map((key) => ({
                key,
                label: key === 'method' ? 'Method' : 'Ingredients',
                go: () => {
                  setTab(key)
                  body.current?.scrollTo(0, 0)
                },
              }))}
            />
          </div>
        )}

        <div ref={body} className="min-h-0 flex-1 overflow-y-auto @3xl:grid @3xl:grid-cols-[minmax(16rem,2fr)_3fr] @3xl:overflow-hidden">
          <div
            className={clsx(
              'border-line px-4 pt-5 pb-6 @3xl:overflow-y-auto @3xl:border-r @3xl:px-6',
              cooking && tab === 'method' && '@max-3xl:hidden',
            )}
          >
            {recipe.image && !cooking && (
              <img
                src={recipe.image}
                alt=""
                className="mb-5 aspect-[16/9] max-h-[45vh] w-full rounded-2xl bg-raised object-cover @3xl:aspect-[4/3]"
              />
            )}
            {!cooking && <h1 className="text-[1.6em] leading-tight font-bold tracking-tight">{item.title || 'Untitled recipe'}</h1>}
            {facts.length > 0 && (cooking ? <FactsLine facts={facts} /> : <FactChips facts={facts} />)}
            {!cooking && (
              <>
                {recipe.description && <p className="mt-4 text-[0.9em] leading-relaxed text-muted">{recipe.description}</p>}
                <div className="mt-4 flex flex-wrap items-center gap-2">
                  <button
                    onClick={() => {
                      setCooking(true)
                      body.current?.scrollTo(0, 0)
                    }}
                    className="press flex items-center gap-2 rounded-full btn-accent bg-accent px-5 py-2.5 text-[0.9em] @3xl:px-4 font-semibold text-white"
                  >
                    <ChefHat size={18} /> Start cooking
                  </button>
                  <button
                    onClick={onEdit}
                    className="press flex items-center gap-1.5 rounded-full bg-raised px-4 py-2.5 text-[0.85em] text-muted hover:text-ink @3xl:px-3"
                  >
                    <Pencil size={15} /> Edit
                  </button>
                  <PlanButton itemId={item.id} scale={scale} />
                  {ticked && (
                    <IconButton label="Untick everything" onClick={() => setTicks({ ingredients: [], steps: [] })}>
                      <RotateCcw size={18} />
                    </IconButton>
                  )}
                </div>
              </>
            )}

            <div className={clsx('mb-2 flex items-center gap-2', cooking ? 'mt-4' : 'mt-7')}>
              <SectionTitle className="mb-0">Ingredients</SectionTitle>
              <Servings base={base} scale={scale} onChange={setScale} />
            </div>
            <Ingredients
              groups={recipe.ingredients}
              scale={scale}
              ticked={ticks.ingredients}
              onTick={(key) => toggle('ingredients', key)}
            />
          </div>

          <div
            className={clsx(
              'px-4 pt-2 pb-[calc(4rem+env(safe-area-inset-bottom))] @3xl:overflow-y-auto @3xl:px-8 @3xl:pt-5',
              cooking && tab === 'ingredients' && '@max-3xl:hidden',
              cooking && '@max-3xl:pt-5',
            )}
          >
            <SectionTitle className={clsx('mt-4 @3xl:mt-0', cooking && '@max-3xl:mt-0')}>Method</SectionTitle>
            {recipe.steps.map((g, gi) => (
              <div key={gi}>
                {g.heading && <GroupTitle>{g.heading}</GroupTitle>}
                <ol className="space-y-2">
                  {g.items.map((line, i) => {
                    const key = `${gi}-${i}`
                    const on = ticks.steps.includes(key)
                    const now = key === current && (cooking || ticked)
                    return (
                      <li
                        key={key}
                        ref={(el) => {
                          if (el) stepRefs.current.set(key, el)
                          else stepRefs.current.delete(key)
                        }}
                      >
                        <Step line={line} number={stepKeys.indexOf(key) + 1} done={on} now={now} onTick={() => toggle('steps', key)} />
                      </li>
                    )
                  })}
                </ol>
              </div>
            ))}

            {recipe.notes.length > 0 && (
              <>
                <SectionTitle className="mt-8">Notes</SectionTitle>
                <div className="space-y-2 text-[0.9em] leading-relaxed text-muted">
                  {recipe.notes.map((note, i) => (
                    <p key={i}>
                      <Measured line={note} />
                    </p>
                  ))}
                </div>
              </>
            )}
            {recipe.source && <SourceLink source={recipe.source} />}
          </div>
        </div>
      </div>
    </div>
  )
}
