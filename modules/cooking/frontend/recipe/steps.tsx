import clsx from 'clsx'
import { Check } from 'lucide-react'
import type { RecipeDoc } from '../recipe'
import { scaleLine } from '../scale'
import { GroupTitle, Measured, Tick } from './parts'

interface IngredientsProps {
  groups: RecipeDoc['ingredients']
  scale: number
  /** The ones ticked off, by group and place in it: "0-2". */
  ticked: string[]
  onTick: (key: string) => void
}

/** The ingredients to tick off, in the amounts for however many it's being made for. */
export function Ingredients({ groups, scale, ticked, onTick }: IngredientsProps) {
  return (
    <>
      {groups.map((g, gi) => (
        <div key={gi}>
          {g.heading && <GroupTitle>{g.heading}</GroupTitle>}
          <ul>
            {g.items.map((line, i) => {
              const key = `${gi}-${i}`
              const on = ticked.includes(key)
              return (
                <li key={key}>
                  <button
                    onClick={() => onTick(key)}
                    className="flex w-full items-start gap-3 border-b border-line/70 py-[0.6em] text-left"
                  >
                    <Tick on={on} />
                    <span className={clsx('leading-snug', on && 'text-faint line-through')}>
                      <Measured line={scaleLine(line, scale)} boldAmount />
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        </div>
      ))}
    </>
  )
}

interface StepProps {
  line: string
  number: number
  done: boolean
  /** The step being worked on. */
  now: boolean
  onTick: () => void
}

export function Step({ line, number, done, now, onTick }: StepProps) {
  return (
    <button
      onClick={onTick}
      className={clsx(
        'flex w-full items-start gap-4 rounded-2xl px-3 py-3 text-left transition',
        now ? 'bg-accent-soft ring-1 ring-accent/30' : 'active:bg-raised',
        done && 'opacity-45',
      )}
    >
      <span
        className={clsx(
          'mt-[0.05em] grid size-[1.9em] shrink-0 place-items-center rounded-full text-[0.85em] font-bold',
          done || now ? 'bg-accent text-white' : 'bg-raised text-muted',
        )}
      >
        {done ? <Check size={16} strokeWidth={3} className="animate-tick" /> : number}
      </span>
      <span className="leading-relaxed">
        <Measured line={line} />
      </span>
    </button>
  )
}
