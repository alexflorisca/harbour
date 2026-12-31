import { parseISO } from "date-fns";
import type { SmallThing, SmallThings } from "@/module";
import { api, type Habit } from "./api";
import { firstDay, iso } from "./progress";
import { daysAt, tick, TIMES, timesOf, type Part, type Time } from "./times";

/** Home has nothing to tick before the day has begun. */
const DAY_BEGINS = 5;

const partOf = (hour: number): Part =>
  hour < 12 ? "morning" : hour < 17 ? "afternoon" : "evening";

const keyOf = (day: string) => ["habits", firstDay(parseISO(day))];

/** A habit at one of its times, in one word for Home. */
const idOf = (h: Habit, time: Time) => `${h.id} ${time}`;

/** Habits for this part of the day, then those for any time, without those that have had their days this week. */
export function toDo(habits: Habit[], now: Date): SmallThing[] {
  if (now.getHours() < DAY_BEGINS) return [];
  const day = iso(now);
  const since = firstDay(now);
  return [partOf(now.getHours()), "any" as const].flatMap((time) =>
    habits
      .filter((h) => {
        const days = daysAt(h, time);
        return (
          timesOf(h).includes(time) &&
          !days.includes(day) &&
          (h.per_week === 7 ||
            days.filter((d) => d >= since).length < h.per_week)
        );
      })
      .map((h) => ({ id: idOf(h, time), text: h.name })),
  );
}

/** Habits done on a day, at any of their times. */
export const done = (habits: Habit[], day: string): SmallThing[] =>
  habits
    .filter((h) => TIMES.some((t) => daysAt(h, t).includes(day)))
    .map((h) => ({ id: h.id, text: h.name }));

/** Habits on Home. */
export const today: SmallThings = {
  key: keyOf,
  load: (day) => api.habits(firstDay(parseISO(day))),
  toDo: (data, now) => toDo(data as Habit[], now),
  done: (data, day) => done(data as Habit[], day),
  tick: async (qc, id, day, isDone) => {
    const [habit, time] = id.split(" ") as [string, Time];
    // A list already on its way would show it as it was.
    await qc.cancelQueries({ queryKey: keyOf(day) });
    qc.setQueryData<Habit[]>(keyOf(day), (list) =>
      list?.map((h) => (h.id === habit ? tick(h, day, time, isDone) : h)),
    );
    try {
      await api.setHabitDay(
        habit,
        day,
        isDone,
        time === "any" ? undefined : time,
      );
    } catch (e) {
      void qc.invalidateQueries({ queryKey: ["habits"] });
      throw e;
    }
  },
  label: "Habits",
  to: "/habits",
};
