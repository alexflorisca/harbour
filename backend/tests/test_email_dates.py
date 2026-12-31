"""Bookings and deadlines in emails become reminders on the email."""

from datetime import date, timedelta

import pytest
from app import email_dates
from test_drive_and_trash import drain, install  # noqa: F401
from test_gmail import FakeGmail, client, gmail  # noqa: F401

SENT = date(2026, 12, 1)


def test_a_flight_booking_leaves_a_reminder_on_the_day():
    text = """Thanks for booking with British Airways.
Booking reference: XK7Q2P
Booked on 1 December 2026
Outbound: Fri 12 Dec, flight BA 117 departs London Heathrow at 08:25
Return: Sun 21 Dec, flight BA 116"""
    found = email_dates.booking("Your flight booking confirmation", text, SENT)
    assert found == [
        {"date": "2026-12-12", "what": "Flight BA117: Flight booking confirmation · 08:25 · ref XK7Q2P", "kind": "Flight BA117",
         "time": "08:25"},
        {"date": "2026-12-21", "what": "Flight back: Flight booking confirmation"},
    ]


def test_a_hotel_stay_has_check_in_and_check_out():
    text = "Your reservation at Hotel Indigo is confirmed.\nCheck-in: 3 January 2027 from 3pm\nCheck-out: 5 January 2027\nConfirmation number 88213344"
    found = email_dates.booking("Reservation confirmed - Hotel Indigo Leeds", text, SENT)
    assert [d["date"] for d in found] == ["2027-01-03", "2027-01-05"]
    assert found[0]["what"].startswith("Hotel: ") and "3pm · ref 88213344" in found[0]["what"]
    assert found[1]["what"].startswith("Check out: ")


def test_years_are_filled_in_from_when_the_email_was_sent():
    text = "Table for 2 at Dishoom, Thursday 8 January at 7.30pm. Reference: DSH4471"
    assert email_dates.booking("Your table is booked", text, SENT)[0]["date"] == "2027-01-08"


def test_marketing_and_cancellations_are_not_bookings():
    assert not email_dates.booking("Flights to Spain from £29 - book now", "Fly on 12 Dec", SENT)
    assert not email_dates.booking("Your booking has been cancelled", "Hotel stay on 12 Dec", SENT)
    assert not email_dates.booking("Lunch?", "Shall we get lunch on 12 Dec?", SENT)


def test_deadlines_become_reminders():
    text = """Your council tax bill is ready.
Please pay by 15 January 2027 to avoid a reminder notice.
RSVP by Friday 12 December so we can book the table.
Our sale ends on 20 December."""
    found = email_dates.deadlines("Council tax bill 2026/27", text, SENT)
    assert found == [
        {"date": "2027-01-15", "what": "Pay: Council tax bill 2026/27"},
        {"date": "2026-12-12", "what": "Reply: Council tax bill 2026/27"},
    ]
    assert email_dates.deadlines("Passport", "Your passport expires on 3 March 2027.", SENT)[0]["what"] == "Renew: Passport"
    assert not email_dates.deadlines("Order", "Your parcel will be delivered by 14 December.", SENT)


def test_synced_emails_get_their_reminders(gmail, client):
    soon = date.today() + timedelta(days=10)
    gmail.add("b1", "Your Eurostar e-tickets", f"Booking reference: QWERTY1\nTrain to Paris on {soon:%d %B %Y} at 09:01")
    gmail.add("p1", "Water bill", f"Please pay by {soon:%d %B %Y}.")
    client.post("/api/gmail/sync")
    drain()
    upcoming = {r["text"]: r["due"] for r in client.get("/api/reminders").json()}
    assert upcoming == {
        "Train: Eurostar e-tickets · 09:01 · ref QWERTY1": soon.isoformat(),
        "Pay: Water bill (Ann Lee)": soon.isoformat(),
    }


def test_appointments_name_who_they_are_with():
    text = "Your appointment is confirmed for Mon 7 Dec at 2:45pm."
    found = email_dates.found_in("Subject : Appointment Confirmation", text, SENT, "Willow Yoga <noreply@willow.example>")
    assert found[0]["what"] == "Appointment with Willow Yoga · 2:45pm"


def test_newsletters_leave_no_deadlines_but_bills_still_do():
    footer = "\n\nUnsubscribe from these emails."
    assert not email_dates.deadlines("This week in Quayside Wellness", "Complete the course by 31 December." + footer, SENT)
    assert email_dates.deadlines("Your invoice", "Please pay by 31 December." + footer, SENT)


def test_a_second_email_about_the_same_appointment_adds_nothing(client):
    from app import items
    from app.db import transaction

    soon = date.today() + timedelta(days=5)
    text = f"Your appointment is on {soon:%d %B %Y} at 2:45pm."
    with transaction() as c:
        first = items.create_item(c, kind="document", title="a", source="gmail")
        second = items.create_item(c, kind="document", title="b", source="gmail")
        assert email_dates.remember(c, first, "Thanks for booking", text, date.today(), "Clinic <a@b.c>")
        assert not email_dates.remember(c, second, "Upcoming appointment has changed", text, date.today(), "Clinic <a@b.c>")


def test_re_reading_rewords_reminders_and_keeps_ticks(client):
    from app import items
    from app.db import connect, transaction

    soon = date.today() + timedelta(days=5)
    with transaction() as c:
        item = items.create_item(c, kind="document", title="Bill", source="gmail")
        c.execute("INSERT INTO reminders (id, item_id, due, text, done, source, created_at) VALUES "
                  "('r1', ?, ?, 'Pay by today: Bill', 1, 'email', '2026-01-01')", (item, soon.isoformat()))
        c.execute("INSERT INTO reminders (id, item_id, due, text, source, created_at) VALUES "
                  "('r2', ?, ?, 'Complete by today: Bill', 'email', '2026-01-01')", (item, (soon + timedelta(days=1)).isoformat()))
        email_dates.refresh(c, item, "Bill", f"Please pay by {soon:%d %B %Y}.", date.today(), "Water Co")
    with connect() as c:
        rows = [tuple(r) for r in c.execute("SELECT id, text, done FROM reminders WHERE item_id = ?", (item,))]
    assert rows == [("r1", "Pay: Bill (Water Co)", 1)]


def test_a_cancellation_takes_down_the_booking_reminder(client):
    from app import items
    from app.db import connect, transaction

    soon = date.today() + timedelta(days=5)
    with transaction() as c:
        booked = items.create_item(c, kind="document", title="a", source="gmail")
        cancelled = items.create_item(c, kind="document", title="b", source="gmail")
        email_dates.remember(c, booked, "Appointment confirmed", f"See you on {soon:%d %B %Y} at 2:45pm.",
                             date.today(), "Olu Marsh | Osteopath <a@b.c>")
        assert c.execute("SELECT COUNT(*) FROM reminders").fetchone()[0] == 1
        email_dates.remember(c, cancelled, "Your appointment has been cancelled",
                             f"Your appointment on {soon:%d %B %Y} has been cancelled.", date.today(),
                             "Olu Marsh | Osteopath <a@b.c>")
    with connect() as c:
        assert c.execute("SELECT COUNT(*) FROM reminders").fetchone()[0] == 0
        assert c.execute("SELECT who, day FROM plan_changes").fetchone()["day"] == soon.isoformat()


def test_a_moved_booking_moves_its_reminder(client):
    from app import items
    from app.db import connect, transaction

    soon, later = date.today() + timedelta(days=5), date.today() + timedelta(days=9)
    with transaction() as c:
        booked = items.create_item(c, kind="document", title="a", source="gmail")
        moved = items.create_item(c, kind="document", title="b", source="gmail")
        email_dates.remember(c, booked, "Appointment confirmed", f"See you on {soon:%d %B %Y} at 2:45pm.",
                             date.today(), "Bright Dental <a@b.c>")
        email_dates.remember(c, moved, "Your appointment has been rescheduled",
                             f"Your appointment on {soon:%d %B %Y} has been moved to {later:%d %B %Y}.", date.today(),
                             "Bright Dental <a@b.c>")
    with connect() as c:
        assert [r["due"] for r in c.execute("SELECT due FROM reminders")] == [later.isoformat()]


def test_newsletters_about_cancelling_change_nothing():
    assert not email_dates.change("Cancel any time", "Unsubscribe. Your subscription can be cancelled.", SENT)
    assert not email_dates.change("Changes to our terms", "We've updated our terms.", SENT)


def spoken(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def emails(*all_, read=("remember",)):
    """Reminders left by emails (subject, text, sent, sender) that arrive in order, as (due, text, source)."""
    from app import items
    from app.db import connect, transaction

    with transaction() as c:
        ids = [items.create_item(c, kind="document", title=e[0], source="gmail") for e in all_]
        for how in read:
            for item, e in zip(ids, all_, strict=True):
                getattr(email_dates, how)(c, item, *e)
    with connect() as c:
        return [tuple(r) for r in c.execute("SELECT due, text, source FROM reminders ORDER BY due, text")]


OSTEOPATH = "Sam Reed | Osteopath <a@b.example>"
RULE = "-" * 80


def moved(old: date, new: date) -> tuple:
    return ("Your Booking Has Moved: Appointment", f"""The following appointment has been rescheduled.
{RULE}
{spoken(old)} - 2:45pm GMT
STANDARD Return Appointment with  Sam Reed

New appointment details are as follows:
{RULE}
{spoken(new)} - 12:00pm GMT
STANDARD Return Appointment with Sam Reed""", date.today(), OSTEOPATH)


@pytest.mark.parametrize("read", [("remember",), ("remember", "refresh"), ("remember", "refresh", "refresh")])
@pytest.mark.parametrize("days", [1, 19])
def test_a_move_under_a_heading_leaves_one_booking_at_the_new_time(client, read, days):
    old = date.today() + timedelta(days=10)
    new = old + timedelta(days=days)
    booked = ("Thanks for Booking", f"Your upcoming appointments are:\n\n{spoken(old)} - 2:45pm GMT\nSTANDARD Return Appointment",
              date.today() - timedelta(days=4), OSTEOPATH)
    assert emails(booked, moved(old, new), read=read) == [
        (new.isoformat(), "Appointment with Sam Reed | Osteopath · 12:00pm", "email")]


def test_a_move_is_remembered_when_there_is_nothing_to_move(client):
    old, new = date.today() + timedelta(days=10), date.today() + timedelta(days=19)
    assert emails(moved(old, new)) == [(new.isoformat(), "Appointment with Sam Reed | Osteopath · 12:00pm", "email")]


def test_a_move_leaves_what_the_user_wrote_alone(client):
    from app import items
    from app.db import connect, transaction

    old, new = date.today() + timedelta(days=10), date.today() + timedelta(days=19)
    with transaction() as c:
        item = items.create_item(c, kind="document", title="a", source="gmail")
        c.execute("INSERT INTO reminders (id, item_id, due, text, done, source, created_at) VALUES "
                  "('mine', ?, ?, 'Appointment with Sam Reed · 2:45pm', 1, 'manual', '2026-01-01')", (item, old.isoformat()))
    emails(moved(old, new))
    with connect() as c:
        rows = [tuple(r) for r in c.execute("SELECT due, done, source FROM reminders ORDER BY due")]
    assert rows == [(old.isoformat(), 1, "manual"), (new.isoformat(), 0, "email")]


def test_a_day_that_has_just_been_is_not_next_year():
    # 11 November 2026 is a Wednesday.
    def day(text):
        return email_dates.find_dates(text, date(2026, 11, 26))[0].day

    assert day("from Wednesday Nov 11") == date(2026, 11, 11)
    assert day("on Wed 11 November") == date(2026, 11, 11)
    assert day("on Thursday 11 November") == date(2027, 11, 11)
    assert day("on 11 November") == date(2027, 11, 11)


def test_how_long_something_repeats_is_not_a_move():
    text = """This event has been updated
Changed: time

Booking: Lesson with Robin
Weekly from 10:00 to 11:00 on Wednesday from Wednesday Nov 4 to Wednesday
Nov 18"""
    subject = "Updated invitation: Booking: Lesson with Robin @ Weekly from 10:00 to 11:00 on Wednesday"
    assert email_dates.change(subject, text, date(2026, 11, 2), "Robin") is None
    assert email_dates.found_in(subject, text, date(2026, 11, 26), "Robin <r@b.example>") == []
    real = email_dates.change("Your appointment has changed", "It has moved from Wed Nov 4 to Wed Nov 18 at 3pm.", date(2026, 11, 2))
    assert real["new_day"] == "2026-11-18"


def test_when_tickets_go_on_sale_is_not_a_booking():
    sent = date(2026, 12, 8)
    text = "There has been a slight change to the plans, and tickets will now go live @ 6.30pm TOMORROW evening (Wednesday 9th December)."
    assert email_dates.booking("Update: Winter Film Night Tickets", text, sent, "Northwind School") == []
    # Tickets someone has are, whatever else the email says is coming.
    held = f"Your tickets are attached. Friday 18 December at 7pm.\n{text}"
    found = email_dates.booking("Your tickets for Film Night", held, sent, "Northwind School")
    assert [(d["date"], d["kind"]) for d in found] == [("2026-12-18", "Tickets")]


def test_a_night_is_a_hotel_only_when_it_is_stayed():
    def kind(subject, text):
        return email_dates.booking(subject, f"{text} Friday 18 December at 7pm", SENT)[0]["kind"]

    assert kind("Booking confirmed", "Would an extra night be ok, until") == "Hotel"
    assert kind("Booking confirmed", "Three nights from") == "Hotel"
    assert kind("Your tickets for Film Night", "Doors open") == "Tickets"
