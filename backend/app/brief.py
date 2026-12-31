"""The morning brief: what today holds, gathered from tasks, reminders and bookings, and what modules add."""

from datetime import date, timedelta

from . import day_plan, mentions, modules, reminders, task_watch, tasks

AHEAD_DAYS = 7


def build(today: date | None = None) -> dict:
    today = today or date.today()
    iso = today.isoformat()
    week = (today + timedelta(days=AHEAD_DAYS)).isoformat()
    open_tasks = task_watch.in_sight(tasks.list_tasks())
    due = [t for t in open_tasks if t["due"] and t["due"] <= iso]
    coming = [r for r in reminders.upcoming(days_back=3) if r["due"] <= week]
    return {
        "date": iso,
        "tasks": day_plan.with_effort(mentions.in_tasks(due)),
        "open_tasks": len(open_tasks),
        "reminders": coming,
        **modules.brief(today),
    }
