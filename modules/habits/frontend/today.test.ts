import { expect, it } from "vitest";
import type { Habit } from "./api";
import { done, toDo } from "./today";

const habit = (name: string, time: string, more: Partial<Habit> = {}) =>
  ({
    id: name,
    name,
    cue: "",
    time,
    per_week: 7,
    days: [],
    parts: {},
    total: 0,
    ...more,
  }) as Habit;

// A Thursday.
const at = (time: string) => new Date(`2026-12-31T${time}:00`);
const names = (habits: Habit[], time: string) =>
  toDo(habits, at(time)).map((h) => h.text);

it("offers what this part of the day is for, then what is for any time", () => {
  const habits = [
    habit("Water", "any"),
    habit("Stretch", "morning,evening"),
    habit("Walk", "afternoon"),
    habit("Read", "evening"),
  ];
  expect(names(habits, "08:00")).toEqual(["Stretch", "Water"]);
  expect(names(habits, "12:00")).toEqual(["Walk", "Water"]);
  expect(names(habits, "17:00")).toEqual(["Stretch", "Read", "Water"]);
  expect(names(habits, "02:00")).toEqual([]);
});

it("leaves out what is done, or has had its days this week", () => {
  const some = habit("Stretch", "morning,evening", {
    parts: { "2026-12-31": ["morning"] },
  });
  expect(names([some], "08:00")).toEqual([]);
  expect(names([some], "18:00")).toEqual(["Stretch"]);
  expect(
    names(
      [
        habit("Run", "any", {
          per_week: 2,
          days: ["2026-12-28", "2026-12-29"],
        }),
      ],
      "08:00",
    ),
  ).toEqual([]);
  expect(
    names(
      [
        habit("Run", "any", {
          per_week: 2,
          days: ["2026-12-26", "2026-12-29"],
        }),
      ],
      "08:00",
    ),
  ).toEqual(["Run"]);
});

it("counts a habit as done once, with any of its times ticked", () => {
  const some = habit("Stretch", "morning,evening", {
    parts: { "2026-12-31": ["morning"] },
  });
  expect(
    done(
      [
        some,
        habit("Read", "evening", { days: ["2026-12-31"] }),
        habit("Walk", "any"),
      ],
      "2026-12-31",
    ).map((h) => h.text),
  ).toEqual(["Stretch", "Read"]);
});
