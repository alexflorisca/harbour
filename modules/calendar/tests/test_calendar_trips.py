"""Trips: found from bookings in emails and the calendar, kept in step with them, and shown day by day."""

from datetime import date, datetime, timedelta

import pytest
from test_calendar_days import client  # noqa: F401

TODAY = date.today()


def on(days: int) -> date:
    return TODAY + timedelta(days=days)


def said(d: date) -> str:
    return f"{d:%d %B %Y}"


def email(subject: str, text: str, sender: str = "Harbour Air <no-reply@air.example>", files: tuple = ()) -> str:
    """An email as it is after indexing: its item, its message, and the reminders its bookings leave."""
    from app import email_dates, items
    from app.db import new_id, transaction

    with transaction() as c:
        item = items.create_item(c, kind="document", title=subject, source="gmail")
        c.execute("UPDATE items SET extracted_text = packtext(?) WHERE id = ?", (text, item))
        message = new_id()
        c.execute("INSERT INTO gmail_messages (id, thread_id, item_id, sender, sent_at) VALUES (?, ?, ?, ?, ?)",
                  (message, message, item, sender, TODAY.isoformat()))
        for n, (name, mime) in enumerate(files):
            c.execute("INSERT INTO gmail_attachments (message_id, part_id, filename, mime) VALUES (?, ?, ?, ?)",
                      (message, str(n), name, mime))
        email_dates.remember(c, item, subject, text, TODAY, sender)
    return item


def flights(out: date, back: date, **more) -> str:
    return email("Your flight booking is confirmed", f"""Booking reference: K7Q2MX
Outbound: {said(out)} at 06:50, flight TP1363, London Gatwick (LGW) to Lisbon (LIS)
Return: {said(back)} at 18:10, flight TP1366, Lisbon (LIS) to London Gatwick (LGW)""", **more)


def hotel(first: date, last: date) -> str:
    return email("Your reservation at Casa do Rio is confirmed",
                 f"Three nights in Lisbon.\nCheck-in: {said(first)} from 3pm\nCheck-out: {said(last)}\nConfirmation number 88213344",
                 "Casa do Rio <stay@casa.example>")


def event(title: str, start: str, end: str, all_day: bool = False, location: str = "", **more) -> dict:
    """An event in the calendar: as the hourly copy has it, and as Google gives it for the days."""
    from app.db import new_id, transaction

    e = {"id": new_id(), "title": title, "all_day": all_day, "start": start, "end": end, "location": location, "link": None, **more}
    with transaction() as c:
        c.execute("INSERT INTO calendar_events (id, title, location, start, end, all_day) VALUES (?, ?, ?, ?, ?, ?)", (e["id"], title, location, start, end, int(all_day)))
    return e


def at(d: date, hour: str) -> str:
    return datetime.fromisoformat(f"{d}T{hour}").astimezone().isoformat()


@pytest.fixture
def google(monkeypatch):
    """The calendar, holding what a test puts in the list."""
    from app import gcal
    from app.modules.calendar.backend import calendar

    held: list[dict] = []
    monkeypatch.setattr(gcal, "accounts", lambda: [""])
    monkeypatch.setattr(calendar, "_events", lambda start, days: (held, None))
    return held


def found(client):  # noqa: F811
    from app.modules.calendar.backend import trips

    trips.refresh()
    return [(t["title"], t["first"], t["last"]) for t in client.get("/api/calendar/trips").json()]


def the_page(client):  # noqa: F811
    return client.get(f"/api/calendar/trips/{client.get('/api/calendar/trips').json()[0]['id']}").json()


def titles(page: dict) -> list[list[str]]:
    return [[e["title"] for e in d["entries"]] for d in page["days"]]


def test_flights_and_a_hotel_are_one_trip_shown_day_by_day(client):  # noqa: F811
    flights(on(20), on(23), files=(("Boarding pass.pdf", "application/pdf"), ("logo.png", "image/png"), ("trip.ics", "text/calendar")))
    stay = hotel(on(20), on(23))
    email("Your table is booked", f"Table for 2 at Taberna Azul, {said(on(21))} at 8pm. Reference: TA5531", "Taberna Azul <hi@azul.example>")
    assert found(client) == [("Lisbon", on(20).isoformat(), on(23).isoformat())]

    page = the_page(client)
    assert titles(page) == [["Flight to Lisbon", "Check in at Casa do Rio"], ["Table with Taberna Azul"], [],
                            ["Check out of Casa do Rio", "Flight to London"]]
    out, check_in = page["days"][0]["entries"]
    assert (out["number"], out["ref"], [f["filename"] for f in out["files"]]) == ("TP1363", "K7Q2MX", ["Boarding pass.pdf"])
    assert (check_in["kind"], check_in["email"]) == ("stay", stay)
    assert page["days"][3]["entries"][1]["event"]["start"][11:16] == "18:10"


@pytest.mark.parametrize("make", [
    lambda: email("Your train tickets", f"Outbound: {said(on(9))} at 08:00, London to Leeds. Return: {said(on(9))} at 18:00"),
    lambda: email("Your table is booked", f"Table for 2, {said(on(9))} at 8pm"),
    lambda: email("Your flight booking is confirmed", f"{said(on(9))} at 06:50, London Gatwick (LGW) to Lisbon (LIS)"),
    lambda: email("Car hire booking confirmed", f"Car rental pick-up location: Leeds, {said(on(9))}. Return: {said(on(11))}"),
    lambda: event("Lisbon planning", on(9).isoformat(), on(12).isoformat(), all_day=True),
])
def test_without_a_night_booked_away_there_is_no_trip(client, make):  # noqa: F811
    make()
    assert found(client) == []


def test_journeys_booked_one_way_at_a_time_are_paired_up(client):  # noqa: F811
    for day, title, origin in ((10, "Flight to Lisbon (TP 1363)", "London LGW"), (13, "Flight to London (TP 1366)", "Lisbon LIS"),
                               (24, "Flight to Rome (BA 552)", "London LHR"), (26, "Train to Florence", "Rome Termini"),
                               (30, "Flight to London (BA 553)", "Florence FLR")):
        event(title, at(on(day), "08:00"), at(on(day), "10:00"), location=origin)
    # Not the twelve days at home in between.
    assert found(client) == [("Lisbon", on(10).isoformat(), on(13).isoformat()), ("Florence", on(24).isoformat(), on(30).isoformat())]


def test_a_booking_in_both_the_email_and_the_calendar_shows_once(client, google):  # noqa: F811
    item = flights(on(20), on(23))
    google.append(event("Flight to Lisbon (TP 1363)", at(on(20), "06:50"), at(on(20), "09:40"), location="London LGW"))
    google.append(event("Team meeting", at(on(20), "11:00"), at(on(20), "12:00"), repeats=True))
    google.append(event("Lisbon!", on(20).isoformat(), on(24).isoformat(), all_day=True))
    google.append(event("Fado night", at(on(20), "21:00"), at(on(20), "23:00")))
    assert len(found(client)) == 1
    first = client.get("/api/calendar/days", params={"start": on(20).isoformat(), "days": 1}).json()["days"][0]
    assert [t["title"] for t in first["trips"]] == ["Lisbon"]

    page = the_page(client)
    flight, night = [e for e in page["days"][0]["entries"]]
    assert (flight["title"], flight["email"], flight["ref"], flight["event"]["end"]) == \
        ("Flight to Lisbon", item, "K7Q2MX", at(on(20), "09:40"))
    assert night["title"] == "Fado night"


def test_a_trip_follows_its_bookings(client):  # noqa: F811
    from app import email_dates
    from app.db import connect, transaction

    item = flights(on(20), on(23))
    found(client)
    trip = the_page(client)["id"]
    note = client.post("/api/items", json={"title": "Packing"}).json()["id"]
    client.put(f"/api/calendar/trips/{trip}/items/{note}")

    def moved(first, last):
        with transaction() as c:
            c.execute("UPDATE reminders SET due = ? WHERE item_id = ? AND text NOT LIKE '%back%'", (first.isoformat(), item))
            c.execute("UPDATE reminders SET due = ? WHERE item_id = ? AND text LIKE '%back%'", (last.isoformat(), item))

    moved(on(20), on(25))
    assert found(client) == [("Lisbon", on(20).isoformat(), on(25).isoformat())]
    # Even to days it didn't have before, with its notes.
    moved(on(40), on(43))
    assert found(client) == [("Lisbon", on(40).isoformat(), on(43).isoformat())]
    assert the_page(client)["id"] == trip and [n["title"] for n in the_page(client)["notes"]] == ["Packing"]

    # Cancelled: it goes, unless there is something of the person's own in it.
    with transaction() as c:
        c.execute("DELETE FROM reminders")
    assert len(found(client)) == 1
    client.delete(f"/api/calendar/trips/{trip}/items/{note}")
    assert found(client) == []
    with connect() as c:
        assert c.execute("SELECT 1 FROM items WHERE id = ?", (note,)).fetchone()
    assert email_dates.TRAVEL


def test_what_the_person_chose_is_kept(client):  # noqa: F811
    flights(on(20), on(23))
    found(client)
    trip = the_page(client)["id"]
    client.patch(f"/api/calendar/trips/{trip}", json={"title": "Mum’s birthday"})
    hotel(on(20), on(24))
    assert found(client) == [("Mum’s birthday", on(20).isoformat(), on(24).isoformat())]
    client.patch(f"/api/calendar/trips/{trip}", json={"first": on(19).isoformat()})
    assert found(client) == [("Mum’s birthday", on(19).isoformat(), on(24).isoformat())]

    client.delete(f"/api/calendar/trips/{trip}")
    assert found(client) == []
    assert client.get(f"/api/calendar/trips/{trip}").status_code == 404
    client.patch(f"/api/calendar/trips/{trip}", json={"removed": False})
    assert len(found(client)) == 1


def test_a_trip_added_by_hand_takes_the_bookings_on_its_days(client):  # noqa: F811
    made = client.post("/api/calendar/trips", json={"title": "Portugal", "first": on(19).isoformat(), "last": on(25).isoformat()}).json()
    flights(on(20), on(23))
    assert found(client) == [("Portugal", on(19).isoformat(), on(25).isoformat())]
    assert titles(client.get(f"/api/calendar/trips/{made['id']}").json())[1] == ["Flight to Lisbon"]
    assert client.post("/api/calendar/trips", json={"title": "X", "first": on(9).isoformat(), "last": on(8).isoformat()}).status_code == 422
    assert client.patch(f"/api/calendar/trips/{made['id']}", json={"last": on(1).isoformat()}).status_code == 400


def test_leaving_something_out_and_putting_it_back(client):  # noqa: F811
    flights(on(20), on(23))
    email("Your appointment is confirmed", f"Your dentist appointment is on {said(on(21))} at 9am", "Willow Dental <hi@willow.example>")
    found(client)
    page = the_page(client)
    key = page["days"][1]["entries"][0]["key"]
    client.put(f"/api/calendar/trips/{page['id']}/left-out", params={"key": key})
    page = the_page(client)
    assert page["days"][1]["entries"] == [] and [e["key"] for e in page["left_out"]] == [key]
    client.delete(f"/api/calendar/trips/{page['id']}/left-out", params={"key": key})
    assert the_page(client)["left_out"] == []


def test_notes_that_name_the_place_are_offered(client):  # noqa: F811
    flights(on(20), on(23))
    found(client)
    note = client.post("/api/items", json={"title": "Ideas", "body_html": "<p>Tram 28 in Lisbon</p>"}).json()["id"]
    client.post("/api/items", json={"title": "Bins", "body_html": "<p>Tuesday</p>"})
    page = the_page(client)
    assert [n["id"] for n in page["mentions"]] == [note]
    client.put(f"/api/calendar/trips/{page['id']}/items/{note}")
    page = the_page(client)
    assert page["mentions"] == [] and page["notes"][0]["preview"] == "Tram 28 in Lisbon"
    client.delete(f"/api/items/{note}")
    assert the_page(client)["notes"] == []


def test_home_and_search_know_about_it(client):  # noqa: F811
    from app import records

    flights(on(1), on(4))
    found(client)
    assert client.get("/api/brief").json()["trip"]["title"] == "Lisbon"
    assert [r["link"] for r in records.find("Lisbon", meaning=False) if r["kind"] == "trip"] == [f"/trips?trip={the_page(client)['id']}"]


@pytest.mark.parametrize(("title", "text", "expected"), [
    ("Flight to Lisbon (TP 1363)", "", ("", "Lisbon")),
    ("Booking K1: London Gatwick to Porto", "", ("London", "Porto")),
    ("Booking confirmed", "Outbound London Heathrow (LHR) to New York (JFK) at 06:50", ("London", "New York")),
    ("Your e-ticket", "Flights Monday to Friday. Fly to Your dream", ("", "")),
    ("Trip to Mexico City", "", ("", "Mexico City")),
])
def test_places_in_bookings(title, text, expected):
    from app.modules.calendar.backend import places

    assert places.journey(title, text) == expected
