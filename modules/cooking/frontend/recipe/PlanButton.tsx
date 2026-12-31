import { addDays, format } from 'date-fns'
import { CalendarPlus } from 'lucide-react'
import { toast } from 'sonner'
import { useState } from 'react'
import PopMenu, { PopMenuItem } from '@/components/PopMenu'
import { api } from '../api'
import { showError } from '@/lib/showError'

/** Puts the recipe on one of the next seven days of the meal plan, at the servings chosen here. */
export function PlanButton({ itemId, scale }: { itemId: string; scale: number }) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)
  const days = Array.from({ length: 7 }, (_, i) => addDays(new Date(), i))
  const add = async (day: Date) => {
    setAnchor(null)
    try {
      await api.addMeal(format(day, 'yyyy-MM-dd'), itemId, scale)
      toast.success(`Added to ${format(day, 'EEEE')}’s meals`)
    } catch (e) {
      showError(e)
    }
  }
  return (
    <>
      <button
        onClick={(e) => setAnchor(e.currentTarget)}
        aria-haspopup="menu"
        aria-expanded={!!anchor}
        className="press flex items-center gap-1.5 rounded-full bg-raised px-4 py-2.5 text-[0.85em] text-muted hover:text-ink @3xl:px-3"
      >
        <CalendarPlus size={15} /> Plan
      </button>
      {anchor && (
        <PopMenu label="Add to the meal plan" heading anchor={anchor} width="w-52" onClose={() => setAnchor(null)}>
          {days.map((d, i) => (
            <PopMenuItem key={i} onClick={() => void add(d)}>
              {i === 0 ? 'Today' : i === 1 ? 'Tomorrow' : format(d, 'EEEE d MMM')}
            </PopMenuItem>
          ))}
        </PopMenu>
      )}
    </>
  )
}
