from datetime import date, timedelta

import pytest

from app.spoken import day_and_time, named, time_in


@pytest.mark.parametrize("said, at, minutes, rest", [
    ("lunch with Sam at 1", "13:00", None, "lunch with Sam"),
    ("swimming at 9:30 for an hour and a half", "09:30", 90, "swimming"),
    ("review from 3 to 4.30 pm", "15:00", 90, "review"),
    ("drinks at half past six", "18:30", None, "drinks"),
    ("a call at quarter to nine", "08:45", None, "a call"),
    ("run tomorrow morning at seven", "07:00", None, "run tomorrow morning"),
    ("dinner 8pm", "20:00", None, "dinner"),
    ("train at 12 a.m.", "00:00", None, "train"),
    ("lunch at noon for 45 minutes", "12:00", 45, "lunch"),
    ("a trip to 4 museums", None, None, "a trip to 4 museums"),
    ("meet at 45 Mill Lane", None, None, "meet at 45 Mill Lane"),
])
def test_a_time_is_read_out_of_what_was_said(said, at, minutes, rest):
    found = time_in(said)
    assert (found[0], found[1], found[2].strip()) == (at, minutes, rest)


def test_a_day_is_named_as_people_say_it():
    today = date.today()
    assert day_and_time(today.isoformat()) == "Today"
    assert day_and_time((today + timedelta(days=1)).isoformat(), "15:00") == "Tomorrow, 15:00"
    assert day_and_time((today + timedelta(days=4)).isoformat()) == (today + timedelta(days=4)).strftime("%A")


def test_a_thing_is_found_by_part_of_its_name_only_when_there_is_no_doubt():
    things = [(n, n) for n in ("Boston fern", "Spider plant", "Morning stretches", "Evening stretches")]
    assert named("the fern", things) == "Boston fern"
    assert named("my morning stretches", things) == "Morning stretches"
    assert named("stretches", things) is None
    assert named("the", things) is None
