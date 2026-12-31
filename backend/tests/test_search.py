import os
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    from app.config import get_settings

    os.environ["HARBOUR_DATA_DIR"] = str(tmp_path_factory.mktemp("search"))
    os.environ.update(HARBOUR_AI="off", HARBOUR_APP_TOKEN="", HARBOUR_STORAGE_BACKEND="local", HARBOUR_AUTO_TITLES="off",
                      HARBOUR_SEMANTIC="off")
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app
    from app.search.vocabulary import vocabulary

    init_db()
    vocabulary().reset()
    yield TestClient(app)
    get_settings.cache_clear()


def note(client, title, body="", **extra):
    return client.post("/api/items", json={"title": title, "body_html": f"<p>{body}</p>", **extra}).json()["id"]


def search(client, q, **params):
    return client.get("/api/items", params={"q": q, **params}).json()


def ids(client, q, **params):
    return [i["id"] for i in search(client, q, **params)["items"]]


def fresh_vocab():
    from app.search.vocabulary import vocabulary

    vocabulary().loaded = 0


def test_misspelt_words_still_find_items(client):
    item = note(client, "Mortgage statement", "Annual statement from the building society about the mortgage")
    fresh_vocab()
    result = search(client, "morgage")
    assert [i["id"] for i in result["items"]] == [item]
    assert result["corrected"] == "mortgage"
    assert result["uncorrected"] == '"morgage"'
    assert search(client, '"morgage"')["corrected"] is None

    assert ids(client, "mortagge statment") == [item]
    assert ids(client, "mortgage") == [item]
    assert search(client, "mortgage")["corrected"] is None


def test_corrections_needing_more_edits_than_the_best_are_dropped(client):
    meant = note(client, "Plumber invoice", "Fixed the leaking plumber's trap")
    note(client, "Lumber yard", "Timber and lumber prices")
    fresh_vocab()
    assert ids(client, "plumbr") == [meant]


def test_prefixes_are_not_treated_as_typos(client):
    item = note(client, "Passport renewal", "Renew passport before the trip")
    fresh_vocab()
    result = search(client, "passp")
    assert item in [i["id"] for i in result["items"]]
    assert result["corrected"] is None


def test_a_word_ending_in_one_letter_after_an_apostrophe_is_matched_whole(client):
    from app.search.fts import fts_query

    assert fts_query("it's") == '"it\'s"' and fts_query("Time’s") == '"Time s"'
    assert fts_query("o'neill") == '("o\'neill" OR "o\'neill"*)' and fts_query("1.5") == '("1.5" OR "1.5"*)'
    kept = note(client, "Won't fix", "It's not what you know")
    note(client, "Won someone", "It seems fine")
    assert ids(client, "it's") == [kept] and ids(client, "won't", semantic=False) == [kept]


def test_operators_filter_results(client):
    nb = client.post("/api/notebooks", json={"name": "Finance"}).json()["id"]
    filed = note(client, "Council tax bill", "Council tax band D", notebook_id=nb, tags=["bills"])
    other = note(client, "Council meeting notes", "Parking discussed at council", tags=["local"])

    assert set(ids(client, "council")) == {filed, other}
    assert ids(client, "council tag:bills") == [filed]
    assert ids(client, "council #local") == [other]
    assert ids(client, "council -tag:bills") == [other]
    assert ids(client, 'council in:"finance"') == [filed]
    assert ids(client, "council type:audio") == []
    assert set(ids(client, "council type:note")) == {filed, other}
    assert ids(client, "council after:2999") == []
    assert set(ids(client, "council before:2999-01")) == {filed, other}
    assert ids(client, "council -parking") == [filed]


def test_operators_alone_list_matching_items(client):
    pinned = note(client, "Wifi password", "On the router")
    client.patch(f"/api/items/{pinned}", json={"pinned": True})
    assert ids(client, "is:pinned") == [pinned]


def test_notebook_names_and_attachment_names_are_searchable(client):
    nb = client.post("/api/notebooks", json={"name": "Allotment"}).json()["id"]
    item = note(client, "Seed order", "Tomatoes and beans", notebook_id=nb)
    assert ids(client, "allotment") == [item]

    attached = note(client, "Misc")
    client.post(f"/api/items/{attached}/attachments",
                files=[("files", ("kitchen-floorplan.txt", b"measurements", "text/plain"))])
    assert attached in ids(client, "floorplan")


def test_title_matches_rank_above_body_mentions(client):
    body_only = note(client, "Holiday ideas", "Maybe visit Lisbon or Porto, check the dentist first")
    titled = note(client, "Dentist appointment", "Tuesday 3pm, bring the forms")
    assert ids(client, "dentist")[:2] == [titled, body_only]


def test_parse_dates():
    from app.search.query import parse

    p = parse("tax before:2024-03 after:2023")
    assert p.text == "tax"
    assert p.before == "2024-03-01"
    assert p.after == "2024-01-01"
    assert parse("x after:2024-12").after == "2025-01-01"
    assert parse("x after:2024-02-28").after == "2024-02-29"
    assert parse("type:unknown words").text == "type:unknown words"


def test_placeholder_titles_from_other_apps_count_as_missing():
    from app.titles import needs_title

    assert needs_title("Untitled Note", False)
    assert needs_title("untitled", False)
    assert needs_title("New note 3", False)
    assert not needs_title("Untitled thoughts on the garden", False)
    assert not needs_title("IMG_2041", False)
    assert needs_title("IMG_2041", True)


def test_edits_keep_earlier_versions_that_can_be_restored(client, monkeypatch):
    item = note(client, "Packing list", "Passport, charger")
    client.patch(f"/api/items/{item}", json={"body_html": "<p>Passport, charger, socks</p>"})
    client.patch(f"/api/items/{item}", json={"body_html": "<p>Passport, charger, socks, hat</p>"})
    revs = client.get(f"/api/items/{item}/revisions").json()
    # Quick successive edits are one editing session: only the version before it is kept.
    assert [r["preview"] for r in revs] == ["Passport, charger"]

    from app import items as items_mod

    monkeypatch.setattr(items_mod, "REVISION_GAP_SECONDS", 0)
    client.patch(f"/api/items/{item}", json={"body_html": "<p>Everything deleted</p>"})
    revs = client.get(f"/api/items/{item}/revisions").json()
    assert revs[0]["preview"] == "Passport, charger, socks, hat"

    restored = client.post(f"/api/items/{item}/revisions/{revs[0]['id']}/restore").json()
    assert restored["body_text"] == "Passport, charger, socks, hat"
    revs = client.get(f"/api/items/{item}/revisions").json()
    assert revs[0]["preview"] == "Everything deleted"
    assert client.get(f"/api/items/{item}/revisions/{revs[0]['id']}").json()["body_html"] == "<p>Everything deleted</p>"


def test_unchanged_saves_and_tag_changes_make_no_revision(client):
    item = note(client, "Plain", "Same text")
    client.patch(f"/api/items/{item}", json={"body_html": "<p>Same text</p>", "tags": ["x"]})
    client.patch(f"/api/items/{item}", json={"pinned": True})
    assert client.get(f"/api/items/{item}/revisions").json() == []


def test_reminders_can_be_added_completed_and_subscribed_to(client):
    from datetime import date, timedelta

    item = note(client, "MOT", "Car MOT due")
    soon = (date.today() + timedelta(days=10)).isoformat()
    later = (date.today() + timedelta(days=40)).isoformat()
    r1 = client.post(f"/api/items/{item}/reminders", json={"due": later, "text": "Insurance renews"}).json()
    r2 = client.post(f"/api/items/{item}/reminders", json={"due": soon, "text": "MOT due"}).json()
    assert client.post(f"/api/items/{item}/reminders", json={"due": "31/12/2026", "text": "x"}).status_code == 400

    upcoming = client.get("/api/reminders").json()
    assert [r["text"] for r in upcoming if r["item_id"] == item] == ["MOT due", "Insurance renews"]
    assert upcoming[0]["item_title"] == "MOT"
    assert [r["text"] for r in client.get(f"/api/items/{item}").json()["reminders"]] == ["MOT due", "Insurance renews"]

    client.patch(f"/api/reminders/{r2['id']}", json={"done": True})
    assert r2["id"] not in [r["id"] for r in client.get("/api/reminders").json()]

    feed = client.get("/api/calendar.ics")
    assert feed.status_code == 200 and "text/calendar" in feed.headers["content-type"]
    assert "SUMMARY:Insurance renews" in feed.text and f"DTSTART;VALUE=DATE:{later.replace('-', '')}" in feed.text
    assert "MOT due" not in feed.text

    client.delete(f"/api/reminders/{r1['id']}")
    assert item not in [r["item_id"] for r in client.get("/api/reminders").json()]


def test_organise_turns_found_dates_into_reminders(client, monkeypatch):
    from datetime import date, timedelta

    from app.jobs import reading

    item = note(client, "Letter", "Your policy renews soon")
    due = (date.today() + timedelta(days=30)).isoformat()
    result = {"title": "Policy renewal letter", "summary": "Renewal notice.", "tags": ["insurance"], "notebook": None,
              "dates": [{"date": due, "what": "Policy renews"}, {"date": "2001-01-01", "what": "Old"},
                        {"date": "not a date", "what": "Junk"}]}
    monkeypatch.setattr(reading, "suggest", lambda *a: result)
    reading.organise_item(item, {})
    assert [(r["due"], r["text"], r["source"]) for r in client.get(f"/api/items/{item}").json()["reminders"]] == [
        (due, "Policy renews", "auto")]

    # Organising again replaces open automatic reminders instead of piling up duplicates.
    result["dates"] = [{"date": due, "what": "Policy renews on this date"}]
    reading.organise_item(item, {})
    assert [r["text"] for r in client.get(f"/api/items/{item}").json()["reminders"]] == ["Policy renews on this date"]


@pytest.mark.parametrize("edit", [{"text": "Renew the policy online"}, {"due": "2099-06-01"}])
def test_a_found_reminder_you_edit_is_yours_to_keep(client, monkeypatch, edit):
    from app.jobs import reading

    item = note(client, "Letter", "Your policy renews soon")
    result = {"title": "Letter", "summary": "Renewal notice.", "tags": [], "notebook": None,
              "dates": [{"date": "2099-05-01", "what": "Policy renews"}]}
    monkeypatch.setattr(reading, "suggest", lambda *a: result)
    reading.organise_item(item, {})
    [found] = client.get(f"/api/items/{item}").json()["reminders"]
    client.patch(f"/api/reminders/{found['id']}", json=edit)

    # Reading the note again replaces what it found before, but not what you changed.
    result["dates"] = []
    reading.organise_item(item, {})
    [kept] = client.get(f"/api/items/{item}").json()["reminders"]
    assert {k: kept[k] for k in ("due", "text")} == {"due": "2099-05-01", "text": "Policy renews", **edit}


def test_calendar_feed_needs_its_key_when_the_app_has_a_token(client, monkeypatch):
    from app import reminders

    monkeypatch.setattr(reminders, "feed_token", lambda: "k" * 32)
    assert client.get("/api/calendar.ics").status_code == 401
    assert client.get("/api/calendar.ics", params={"key": "k" * 32}).status_code == 200
    assert client.get("/api/reminders/feed").json()["url"].endswith("?key=" + "k" * 32)


def test_links_between_notes_show_as_backlinks(client):
    target = note(client, "Boiler manual")
    source = client.post("/api/items", json={
        "title": "Heating notes", "body_html": f'<p>See <a href="/?item={target}">the manual</a></p>'}).json()["id"]
    assert client.get(f"/api/items/{target}").json()["backlinks"] == [{"id": source, "title": "Heating notes", "kind": "note", "source": "manual"}]

    client.patch(f"/api/items/{source}", json={"body_html": "<p>No link now</p>"})
    assert client.get(f"/api/items/{target}").json()["backlinks"] == []

    client.patch(f"/api/items/{source}", json={"body_html": f'<a href="http://x/?view=all&item={target}">m</a>'})
    client.delete(f"/api/items/{source}")
    assert client.get(f"/api/items/{target}").json()["backlinks"] == []


def test_duplicates_groups_same_file_and_identical_notes(client):
    pdf = b"%PDF-1.4 same bytes"
    a = client.post("/api/upload", files={"files": ("a.pdf", pdf, "application/pdf")}).json()["ids"][0]
    b = client.post("/api/upload", files={"files": ("copy of a.pdf", pdf, "application/pdf")}).json()["ids"][0]
    n1 = client.post("/api/items", json={"title": "x", "body_html": "<p>Gate code is 4471</p>"}).json()["id"]
    n2 = client.post("/api/items", json={"title": "y", "body_html": "<p>Gate  code is 4471</p>"}).json()["id"]
    client.post("/api/items", json={"title": "z", "body_html": "<p>Something else</p>"})

    groups = client.get("/api/duplicates").json()
    sets = [{i["id"] for i in g["items"]} for g in groups]
    assert {a, b} in sets and {n1, n2} in sets
    assert all(g["match"] == "same" for g in groups)

    client.post("/api/duplicates/dismiss", json={"ids": [n1, n2]})
    client.delete(f"/api/items/{b}")
    assert client.get("/api/duplicates").json() == []


def _attach(item_id, *hashes):
    import uuid

    from app.db import transaction

    with transaction() as c:
        c.executemany(
            "INSERT INTO files (id, item_id, storage_key, filename, mime, size, sha256, created_at) "
            "VALUES (?, ?, 'k', 'pixel.gif', 'image/gif', 43, ?, '2026-01-01')",
            [(uuid.uuid4().hex, item_id, h) for h in hashes])


def test_sharing_a_tracking_pixel_does_not_make_notes_duplicates(client):
    from app import duplicates

    voucher = note(client, "Virgin voucher", "Thanks for signing up, here is 20% off your next experience")
    licence = note(client, "DVLA address change", "Step by step: authentication, application, summary, confirmation")
    flight = note(client, "Flight to Porto", "Order AB123C, Bristol to Porto, check-in reference XY9Z88")
    copy = note(client, "Flight to Porto (copy)", "Order AB123C, Bristol to Porto, check-in reference XY9Z88")
    _attach(voucher, "pixel", "logo-a")
    _attach(licence, "pixel")
    _attach(flight, "pixel", "plane")
    _attach(copy, "pixel", "plane")

    sets = [({i["id"] for i in g["items"]}, g["match"]) for g in duplicates.find()]
    assert ({flight, copy}, "same") in sets
    assert not any({voucher, licence} & ids for ids, _ in sets)


def test_clips_from_one_site_are_not_duplicates_for_their_shared_banner(client):
    from app import duplicates

    banner = "We value your privacy. We and our partners store and access information on a device. " * 12
    thai = note(client, "Warm lentil squash salad - olive", banner + "Lentils, squash, lemon")
    burrito = note(client, "Quick flatbread with white cheese - olive", banner + "Flour, yoghurt, cheese")
    again = note(client, "Warm lentil squash salad - olive magazine", banner + "Lentils, squash, lemon, mint")
    for i in (thai, burrito, again):
        _attach(i, "olive-logo")

    sets = [({i["id"] for i in g["items"]}, g["match"]) for g in duplicates.find()]
    assert ({thai, again}, "similar") in sets
    assert not any(burrito in ids for ids, _ in sets)


def test_missing_file_is_404(client):
    from app.storage import get_storage

    item_id = client.post("/api/upload", files={"files": ("gone.txt", b"hello", "text/plain")}).json()["ids"][0]
    f = client.get(f"/api/items/{item_id}").json()["files"][0]
    from app.db import connect
    with connect() as c:
        key = c.execute("SELECT storage_key FROM files WHERE id = ?", (f["id"],)).fetchone()[0]
    get_storage().delete(key)
    assert client.get(f"/api/files/{f['id']}/content").status_code == 404


def test_bulk_actions(client):
    a, b = note(client, "Bulk one", "alpha"), note(client, "Bulk two", "beta")
    nb = client.post("/api/notebooks", json={"name": "Bulkbook"}).json()["id"]
    def post(**body):
        return client.post("/api/items/bulk", json={"ids": [a, b], **body})
    assert post(action="move", notebook_id=nb).json() == {"count": 2}
    assert post(action="tag", tag="batch").status_code == 200
    assert post(action="pin").status_code == 200
    got = client.get(f"/api/items/{a}").json()
    assert got["notebook_id"] == nb and "batch" in got["tags"] and got["pinned"]
    assert {i["id"] for i in search(client, "tag:batch in:Bulkbook")["items"]} == {a, b}
    post(action="untag", tag="batch")
    assert search(client, "tag:batch")["items"] == []
    post(action="trash")
    assert client.get(f"/api/items/{b}").json()["trashed_at"]
    post(action="restore")
    assert not client.get(f"/api/items/{b}").json()["trashed_at"]
    assert post(action="explode").status_code == 400
    assert post(action="tag").status_code == 400
    post(action="trash")
    post(action="delete")
    assert client.get(f"/api/items/{a}").status_code == 404


def test_saved_searches(client):
    saved = client.post("/api/searches", json={"name": "Receipts this year", "query": "type:pdf after:2026-01"}).json()
    assert client.get("/api/searches").json() == [saved]
    client.delete(f"/api/searches/{saved['id']}")
    assert client.get("/api/searches").json() == []
    assert client.post("/api/searches", json={"name": "", "query": "x"}).status_code == 422


def test_jobs_summary(client):
    summary = client.get("/api/jobs/summary").json()
    assert set(summary) == {"running", "queued", "failed", "failed_total"}


def test_typo_of_a_word_saved_moments_ago_is_corrected(client):
    search(client, "zzzz")  # loads the vocabulary
    note(client, "Bike lock", "The combination for the Abus padlock is 1234")
    assert search(client, "padlok")["corrected"] == "padlock"


def test_questions_match_on_their_content_words(client):
    permit = note(client, "Parking permit", "Zone K, 120 a year, renew online")
    assert ids(client, "how much is the parking permit?", semantic=False) == [permit]
    # A query of nothing but stopwords still searches for them.
    who = note(client, "The Who", "Band tickets")
    assert who in ids(client, "the who", semantic=False)


def test_words_side_by_side_rank_above_words_apart(client):
    apart = note(client, "Fire alarm", "Gas boiler serviced. Alarm safety: test monthly. " * 3 + "Gas meter reading 1234.")
    together = note(client, "Landlord checklist", "Gas safety certificate expires in June.")
    found = ids(client, "gas safety", semantic=False)
    assert found.index(together) < found.index(apart)


def test_a_half_typed_word_ranks_titles_starting_with_it_over_stray_whole_words(client):
    from app.search.vocabulary import unfinished

    scan = note(client, "Scanned page", "xylo xylo xylo smudged xylo")
    lessons = [note(client, f"Xylophone lesson {n}", "Scales and mallet grip") for n in range(5)]
    fresh_vocab()
    assert unfinished("xylo") and unfinished("xylop") and not unfinished("xylophone")
    found = ids(client, "xylo")
    assert set(found[:5]) == set(lessons) and found[5] == scan


def test_wrong_tokens_are_limited_per_address(client, monkeypatch):
    from app import ratelimit
    from app.core import common

    monkeypatch.setattr(common.settings, "app_token", "s" * 32)
    monkeypatch.setattr(common, "token_failures", ratelimit.FailureLimit(max_failures=3))
    # A page that hasn't signed in yet sends no token at all; that mustn't lock the address out.
    assert {client.get("/api/items").status_code for _ in range(5)} == {401}
    statuses = [client.post("/api/auth/check", json={"token": "wrong"}).status_code for _ in range(4)]
    assert statuses == [401, 401, 401, 429]
    refused = client.get("/api/items", headers={"Authorization": "Bearer wrong"})
    assert refused.status_code == 429 and int(refused.headers["Retry-After"]) > 0
    # The right token is refused too while the address waits, so guessing can't continue.
    assert client.post("/api/auth/check", json={"token": "s" * 32}).status_code == 429


def test_failure_limit_counts_tries_until_they_succeed_and_forgets_old_ones():
    from app.ratelimit import FailureLimit, address_key

    limit = FailureLimit(max_failures=2, window=0.05)
    wait, stamp = limit.attempt("a")
    limit.succeeded("a", stamp)
    assert limit.attempt("a")[0] == 0 and limit.attempt("a")[0] == 0
    assert limit.attempt("a")[0] > 0 and limit.attempt("b")[0] == 0
    time.sleep(0.06)
    assert limit.attempt("a")[0] == 0
    assert address_key("2001:db8::1") == address_key("2001:db8::2") == "2001:db8::/64"
    assert address_key("::ffff:10.0.0.1") == "10.0.0.1"


def test_evernote_style_operators(client):
    titled = note(client, "Quokka sightings log", "Seen on the island")
    body = note(client, "Island trip", "A quokka came up to the bench")
    checklist = client.post("/api/items", json={"title": "Quokka packing", "body_html":
        '<ul data-type="taskList"><li data-type="taskItem" data-checked="false"><p>quokka hat</p></li></ul>'}).json()["id"]
    tagged = note(client, "Quokka photos", "Pictures", tags=["wildlife"])

    assert ids(client, "intitle:quokka") and body not in ids(client, "intitle:quokka")
    assert set(ids(client, "intitle:quokka")) == {titled, checklist, tagged}
    assert ids(client, "quokka todo:false") == [checklist]
    assert ids(client, "quokka todo:true") == []
    assert set(ids(client, "quokka -tag:*")) == {titled, body, checklist}
    assert ids(client, "quokka tag:*") == [tagged]
    assert set(ids(client, "quokka created:day-1")) == {titled, body, checklist, tagged}
    assert ids(client, "quokka created:2999") == []
    assert ids(client, "quokka updated:week")

    a = note(client, "Wombat burrow", "Deep")
    b = note(client, "Numbat feeding", "Termites")
    assert ids(client, "wombat numbat") == []
    assert set(ids(client, "any: wombat numbat")) == {a, b}


def test_dates_said_in_words_become_filters(client):
    item = note(client, "Echidna notes", "Spiny")
    result = search(client, "echidna this week")
    assert [i["id"] for i in result["items"]] == [item]
    assert result["understood"] == [{"label": "Added this week", "without": "echidna"}]
    assert search(client, "echidna yesterday")["items"] == []
    assert search(client, "echidna")["understood"] == []


def test_relative_dates():
    from datetime import date

    from app.search.query import _relative, parse

    wed = date(2026, 12, 2)
    assert _relative("day-7", wed) == "2026-11-25"
    assert _relative("week", wed) == "2026-11-30"
    assert _relative("month-1", wed) == "2026-11-01"
    assert _relative("year", wed) == "2026-01-01"
    assert _relative("nonsense", wed) is None
    p = parse("receipts from the last 30 days", wed)
    assert (p.text, p.after) == ("receipts", "2026-11-02")


def test_lists_and_searches_sort(client):
    from app.db import transaction

    made = []
    for title, created in (("Okapi beta", "2021-01-01"), ("Okapi alpha", "2023-01-01"), ("Okapi gamma", "2022-01-01")):
        made.append(note(client, title, "okapi forest notes"))
        with transaction() as c:
            c.execute("UPDATE items SET created_at = ? WHERE id = ?", (created + "T00:00:00+00:00", made[-1]))
    beta, alpha, gamma = made
    assert ids(client, "okapi", sort="created") == [alpha, gamma, beta]
    assert ids(client, "okapi", sort="oldest") == [beta, gamma, alpha]
    assert ids(client, "okapi", sort="title") == [alpha, beta, gamma]
    listed = [i["id"] for i in client.get("/api/items", params={"sort": "oldest", "limit": 200}).json()["items"]]
    assert listed.index(beta) < listed.index(gamma) < listed.index(alpha)


def test_amounts_dates_and_rare_prefix_typos_match(client):
    body = "<p>Card payment GROVE LONDON -60.75 on 29/09/2026, total 1,200.00. Folded kip blanket practice.</p>"
    item = client.post("/api/items", json={"title": "Statement amounts", "body_html": body}).json()["id"]
    for q in ("GROVE LONDON -60.75", "total 1,200.00", "payment 29/09/2026"):
        ids = [i["id"] for i in client.get("/api/items", params={"q": q, "semantic": "false"}).json()["items"]]
        assert ids[:1] == [item], q
    ids = [i["id"] for i in client.get("/api/items", params={"q": "kip -blanket", "semantic": "false"}).json()["items"]]
    assert item not in ids


def test_passage_marks_terms_in_long_text():
    from app.search.snippets import HIT_END, HIT_START, passage

    text = ("filler words here " * 20000) + "the migration of the arctic tern by quillfeather " + ("more filler " * 10000)
    p = passage(text, '("migration" OR "migration"*) AND ("quillfeather" OR "quillfeather"*)')
    assert f"{HIT_START}migration{HIT_END}" in p and f"{HIT_START}quillfeather{HIT_END}" in p
    assert len(p) < 400


def test_a_word_found_by_stemming_is_not_corrected(client):
    note(client, "Payroll", "Employee salaries for March")
    note(client, "Lunch", "A green salad")
    fresh_vocab()
    result = search(client, "salary", semantic=False)
    assert result["corrected"] is None
    assert [i["title"] for i in result["items"]] == ["Payroll"]


def test_three_letter_typo_and_id_fragments(client):
    rent = note(client, "Ground rent", "Ground rent due")
    for n in range(5):
        note(client, f"Rent receipt {n}", "rent paid")
    note(client, "Clips", "GOPR1308 GOPR1309 GOPR1310")
    fresh_vocab()
    assert rent in ids(client, "ground rnt", semantic=False)
    assert search(client, "gopro", semantic=False)["corrected"] is None


def test_query_dates_match_titles_written_differently(client):
    item = note(client, "Quaybank statement 14.11.22", "Fees")
    assert ids(client, "quaybank statement 14/11/2022", semantic=False) == [item]


def test_exclusions_alone_list_everything_else(client):
    keep = note(client, "Garden shed", "Paint it")
    gone = note(client, "Quaybank letter", "Bank")
    found = ids(client, "-quaybank", limit=200)
    assert keep in found and gone not in found


def test_pages_go_past_the_fusion_depth(client):
    for n in range(130):
        note(client, f"Invoice {n}", "invoice")
    assert len(ids(client, "invoice", semantic=False, limit=50, offset=100)) >= 30


def test_title_operator_matches_words_not_substrings(client):
    ground = note(client, "Ground floor plan", "x")
    background = note(client, "Background check", "x")
    found = ids(client, "title:ground", semantic=False)
    assert ground in found and background not in found


def test_month_and_year_rank_items_dated_then_first(client):
    april = note(client, "Bank statement 29.04.23", "Opening balance")
    note(client, "Bank statement 30.06.23", "Refund from April 2023 purchase. april april 2023")
    assert ids(client, "bank statement april 2023", semantic=False)[0] == april


def test_previews_skip_attachment_lines(client):
    note(client, "Scanned letters", "📎 doc0490.pdf</p><p>📎 doc0491.pdf</p><p>Water bill for the flat")
    item = next(i for i in search(client, "scanned letters", semantic=False)["items"] if i["title"] == "Scanned letters")
    assert item["preview"].startswith("Water bill")


def test_any_with_quoted_phrases_matches_either(client):
    a = note(client, "Alpha zebra report", "x")
    b = note(client, "Gamma yak memo", "x")
    assert set(ids(client, 'any: "alpha zebra" "gamma yak"', semantic=False)) >= {a, b}


def test_title_operator_works_in_trash(client):
    item = note(client, "Groundwork plan", "x")
    client.delete(f"/api/items/{item}")
    assert item in ids(client, "title:groundwork", trashed="true")


def test_long_text_matched_by_stemming_still_gets_a_snippet(client):
    from app.db import transaction

    item = note(client, "Book", "short")
    with transaction() as c:
        c.execute("UPDATE items SET extracted_text = ? WHERE id = ?", ("filler " * 20000 + "the final invoice was paid", item))
        from app import items as items_mod

        items_mod.reindex(c, item)
    hit = next(i for i in search(client, "finals invoices", semantic=False)["items"] if i["id"] == item)
    assert hit["snippet"] and "invoice" in hit["snippet"]


def test_a_match_in_the_title_alone_shows_the_text_not_the_title_again(client):
    item = note(client, "Walrus feeding rota", "Fish on Mondays.")
    hit = next(i for i in search(client, "walrus", semantic=False)["items"] if i["id"] == item)
    assert not hit["snippet"]
    assert "Fish on Mondays" in hit["preview"]


def test_rerank_blends_with_the_fused_order_and_keeps_exact_titles_first(monkeypatch):
    from app import rerank
    from app.search import ranking

    rows = [{"id": str(n), "title": t, "snippet": None, "preview": ""} for n, t in
            enumerate(["Big book", "ground rent notice", "Answer note", "Other", "Another"])]
    monkeypatch.setattr(rerank, "available", lambda: True)
    monkeypatch.setattr(rerank, "loaded", lambda: True)
    # The reranker likes "Answer note" best and "Big book" least.
    monkeypatch.setattr(rerank, "scores", lambda q, texts: [0.0, 1.0, 9.0, 0.5, 0.2])
    ranking._rerank("notice of yearly payment", rows)
    assert [r["title"] for r in rows][:2] == ["Answer note", "ground rent notice"]
    assert rows[-1]["title"] != "Answer note" and {r["title"] for r in rows} >= {"Big book"}

    rows = [{"id": "a", "title": "Big book", "snippet": None, "preview": ""},
            {"id": "b", "title": "Ground rent notice", "snippet": None, "preview": ""},
            {"id": "c", "title": "Answer", "snippet": None, "preview": ""}]
    monkeypatch.setattr(rerank, "scores", lambda q, texts: [9.0, 0.0, 5.0])
    ranking._rerank("ground rent notice", rows)
    assert rows[0]["title"] == "Ground rent notice"


def test_rerank_failure_keeps_the_order(monkeypatch):
    from app import rerank
    from app.search import ranking

    rows = [{"id": str(n), "title": f"t{n}", "snippet": None, "preview": ""} for n in range(4)]
    monkeypatch.setattr(rerank, "available", lambda: True)
    monkeypatch.setattr(rerank, "loaded", lambda: True)
    monkeypatch.setattr(rerank, "scores", lambda q, texts: (_ for _ in ()).throw(RuntimeError("gpu")))
    ranking._rerank("some longer query", rows)
    assert [r["title"] for r in rows] == ["t0", "t1", "t2", "t3"]


def test_a_result_opened_from_a_search_comes_first_next_time(client):
    for n in range(4):
        client.post("/api/items", json={"title": f"Boiler service {n}", "body_html": "<p>annual boiler service visit</p>"})
    before = [i["id"] for i in client.get("/api/items", params={"q": "boiler service visit"}).json()["items"]]
    picked = before[-1]
    assert client.post("/api/search/opened", json={"q": "Boiler service visit", "item_id": picked}).status_code == 204
    after = [i["id"] for i in client.get("/api/items", params={"q": "boiler service visit"}).json()["items"]]
    assert after[0] == picked and set(after) == set(before)
    # A different search isn't affected, and a deleted item leaves nothing behind.
    assert [i["id"] for i in client.get("/api/items", params={"q": "annual"}).json()["items"]][0] != picked or len(before) == 1
    client.delete(f"/api/items/{picked}")
    client.delete(f"/api/items/{picked}", params={"permanent": True})
    from app.db import connect
    with connect() as c:
        assert c.execute("SELECT count(*) FROM search_opens").fetchone()[0] == 0


def test_opening_an_unknown_item_is_ignored(client):
    assert client.post("/api/search/opened", json={"q": "anything", "item_id": "nope"}).status_code == 204


def test_dates_in_titles_and_opening_text_are_understood():
    from app.search.dates import date_words

    assert date_words("CONTRACT NEW DEC17 final") == "december 2017"
    assert date_words("00012_harbour_14_11_2013") == "november 2013"
    assert date_words("Ground rent April - September 2020") == "april 2020 september 2020"
    assert date_words("market 2020 report") == ""
    assert date_words("Statement", "Statement for: 1 May - 31 May 2021") == "may 2021"
    assert date_words("Notes from 3.2.2021", "Written 5 June 2019") == "february 2021"


def test_a_month_in_the_search_puts_items_dated_then_first(client):
    for month in ("09", "10", "11"):
        client.post("/api/items", json={"title": f"share certificate 2019 {month} 14",
                                        "body_html": "<p>Interim dividend payable to shareholder</p>"})
    got = client.get("/api/items", params={"q": "dividend shareholder october 2019"}).json()["items"]
    assert got[0]["title"] == "share certificate 2019 10 14"


def test_a_long_text_is_embedded_past_forty_passages():
    from app import embeddings

    text = "\n\n".join(f"Paragraph {n} " + "word " * 150 for n in range(120))
    assert len(embeddings.chunk_text(text)) > 100


def test_rerank_is_skipped_when_the_search_is_the_first_title(monkeypatch):
    from app import rerank
    from app.search import ranking

    rows = [{"id": str(n), "title": t, "snippet": None, "preview": ""} for n, t in
            enumerate(["Ground rent notice", "Other", "Another"])]
    monkeypatch.setattr(rerank, "available", lambda: True)
    monkeypatch.setattr(rerank, "loaded", lambda: True)
    monkeypatch.setattr(rerank, "scores", lambda q, texts: pytest.fail("reranked an exact title"))
    ranking._rerank("ground rent notice", rows)
    assert rows[0]["title"] == "Ground rent notice"


def test_statistics_are_gathered_for_the_query_planner(client):
    from app import db

    client.post("/api/items", json={"title": "One", "body_html": "<p>text</p>"})
    db.optimize()
    with db.connect() as c:
        assert c.execute("SELECT count(*) FROM sqlite_master WHERE name = 'sqlite_stat1'").fetchone()[0] == 1


def test_numbers_that_are_not_dates_are_left_alone():
    from app.search.dates import date_words

    for title in ("Meeting notes May 25", "Sizes 8 10 12 14", "Call 07 12 34 56", "Flat 3 12 22 High St"):
        assert date_words(title) == "", title
    assert date_words("x", "Sizes 8 10 12 available") == ""
    assert date_words("Dec '17 notes") == "december 2017"
    assert date_words("Letter 01.02.99") == "february 1999"


def test_the_save_month_is_not_a_keyword(client):
    item = client.post("/api/items", json={"title": "Shopping list", "body_html": "<p>milk eggs bread</p>"}).json()["id"]
    from app.db import connect
    from app.items import keyword_columns
    with connect() as c:
        assert keyword_columns(c, item)[1][4] == ""


def test_an_item_saved_in_the_month_asked_for_ranks_higher(client):
    from app.db import transaction

    old = client.post("/api/items", json={"title": "Self billing terms A", "body_html": "<p>self billing agreement</p>"}).json()["id"]
    client.post("/api/items", json={"title": "Self billing terms B", "body_html": "<p>self billing agreement</p>"})
    with transaction() as c:
        c.execute("UPDATE items SET created_at = '2017-07-25T10:00:00+00:00' WHERE id = ?", (old,))
    assert ids(client, "self billing agreement july 2017")[0] == old


def test_opens_are_learned_for_misspelt_and_filtered_searches(client):
    made = [client.post("/api/items", json={"title": f"Mortgage letter {n}", "body_html": "<p>mortgage offer</p>",
                                            "tags": ["bills"]}).json()["id"] for n in range(4)]
    for q in ("morgage", "mortgage tag:bills"):
        before = ids(client, q)
        picked = before[-1]
        client.post("/api/search/opened", json={"q": q, "item_id": picked})
        assert ids(client, q)[0] == picked, q
        from app.db import transaction
        with transaction() as c:
            c.execute("DELETE FROM search_opens")
    assert len(made) == 4


def test_the_last_result_opened_for_a_search_wins(client):
    for n in range(3):
        client.post("/api/items", json={"title": f"Boiler service {n}", "body_html": "<p>annual boiler service visit</p>"})
    first, second = ids(client, "boiler service visit")[1:3]
    from app.db import transaction
    client.post("/api/search/opened", json={"q": "boiler service visit", "item_id": first})
    with transaction() as c:
        c.execute("UPDATE search_opens SET opened_at = '2000-01-01T00:00:00+00:00'")
        c.execute("UPDATE search_opens SET opened_at = ?", ((__import__("datetime").datetime.now(__import__("datetime").UTC)
                                                             - __import__("datetime").timedelta(minutes=5)).isoformat(),))
    client.post("/api/search/opened", json={"q": "boiler service visit", "item_id": second})
    assert ids(client, "boiler service visit")[0] == second


def test_a_pasted_paragraph_can_be_searched(client):
    client.post("/api/items", json={"title": "Words", "body_html": "<p>word0 word1</p>"})
    q = " ".join(f"word{n}" for n in range(1100))
    assert client.get("/api/items", params={"q": q}).status_code == 200
    assert client.post("/api/search/opened", json={"q": q[:500], "item_id": "x"}).status_code == 204


def test_startup_jobs_run_on_an_older_database(client):
    from app.jobs import indexing
    from app.db import kv_get, kv_set

    client.post("/api/items", json={"title": "Statement 17.12.22", "body_html": "<p>text</p>"})
    kv_set("keyword_index_version", "3")
    kv_set("chunk_cap", None)
    indexing.keyword_reindex(None, {})
    indexing.embed_backfill(None, {})
    assert kv_get("keyword_index_version") == indexing.KEYWORD_INDEX_VERSION


def test_hyphenated_month_and_year_and_future_years():
    from app.search.dates import date_words

    assert date_words("Dec-17 statement") == "december 2017"
    assert date_words("Statement_DEC_17") == "december 2017"
    assert date_words("Payslip Mar-21") == "march 2021"
    assert date_words("MOT due 05.03.28") == "march 2028"
    assert date_words("Meeting notes May 25") == ""


def test_an_open_is_stored_under_the_spelling_the_search_used(client):
    from app.db import connect
    from app.search.history import search_key

    for n in range(6):
        client.post("/api/items", json={"title": f"Radios {n}", "body_html": "<p>old radios</p>"})
    wanted = client.post("/api/items", json={"title": "Grad ratios", "body_html": "<p>grad ratios table</p>"}).json()["id"]
    shown = client.get("/api/items", params={"q": "grad raios"}).json()
    client.post("/api/search/opened", json={"q": "grad raios", "item_id": wanted})
    with connect() as c:
        stored = c.execute("SELECT query FROM search_opens WHERE item_id = ?", (wanted,)).fetchone()[0]
    assert stored == search_key(shown["corrected"])


def test_waking_search_runs_a_keyword_search(client, monkeypatch):
    from app import listing
    from app.search.vocabulary import rebuild_vocab

    for n in range(3):
        client.post("/api/items", json={"title": f"Kestrel sighting {n}", "body_html": "<p>kestrel over the field</p>"})
    rebuild_vocab()
    asked = []
    real = listing.list_items
    monkeypatch.setattr(listing, "list_items", lambda **kw: asked.append(kw) or real(**kw))
    assert client.post("/api/search/warm").status_code < 300
    assert asked and asked[0]["q"] and asked[0]["semantic"] is False


def test_plain_search_ranks_from_the_index_but_drops_items_no_longer_live(client):
    from app.db import transaction

    kept = note(client, "Pangolin sighting log")
    gone = note(client, "Pangolin sighting notes")
    with transaction() as c:
        # Trashed behind the index's back, as a crash between the two writes could leave it.
        c.execute("UPDATE items SET trashed_at = '2026-01-01' WHERE id = ?", (gone,))
    assert ids(client, "pangolin") == [kept]
    assert ids(client, "pangolin", kind="note") == [kept]


def test_receipts_with_the_same_text_are_not_duplicates(client):
    body = "<p>Olu Marsh | Osteopath · £48.00</p>"
    ids = [client.post("/api/items", json={"title": "r", "body_html": body, "tags": ["receipt"]}).json()["id"] for _ in range(2)]
    assert not any(set(ids) & {i["id"] for i in g["items"]} for g in client.get("/api/duplicates").json())


def test_the_loaded_word_list_follows_edits_without_reloading(client, monkeypatch):
    from app.search.vocabulary import vocabulary

    vocab = vocabulary()
    vocab.get()
    loads = []
    real = vocab._load
    monkeypatch.setattr(vocab, "_load", lambda: loads.append(1) or real())
    note = client.post("/api/items", json={"title": "Zanzibarish", "body_html": "<p>quokkatastic plans</p>"}).json()
    words, freq = vocab.get()
    assert "quokkatastic" in freq and words == sorted(words) and "quokkatastic" in words
    client.patch(f"/api/items/{note['id']}", json={"body_html": "<p>plans</p>"})
    words, freq = vocab.get()
    assert "quokkatastic" not in freq and "quokkatastic" not in words
    assert not loads
    vocab.refresh_if_grown()
    assert not loads


def test_the_word_list_loads_on_a_computer_that_has_only_just_started(client, monkeypatch):
    from app.search import vocabulary

    client.post("/api/items", json={"title": "Zanzibarish"})
    monkeypatch.setattr(vocabulary.time, "monotonic", lambda: 5.0)
    assert "zanzibarish" in vocabulary.Vocabulary().get()[0]


def test_an_index_with_a_copy_of_its_text_moves_to_one_without(client):
    from app import db, schema
    from app.db import connect, init_db
    from app.items import index_keywords, keyword_columns
    from app.search.vocabulary import rebuild_vocab

    item = client.post("/api/items", json={"title": "Quince preserve", "body_html": "<p>Simmer the quinces slowly</p>"}).json()["id"]
    with connect() as c:
        # An index made before: the text kept in the index, and no recorded words.
        # Earlier tests leave items trashed behind the index's back; take them out first.
        for (i,) in c.execute("SELECT item_id FROM items_fts").fetchall():
            if not keyword_columns(c, i):
                index_keywords(c, i)
        ids = [r[0] for r in c.execute("SELECT item_id FROM items_fts")]
        vocab = sorted(map(tuple, c.execute("SELECT word, n FROM vocab")))
        c.execute("DROP TABLE items_fts")
        c.execute("DROP TABLE IF EXISTS items_fts_content")  # SQLite 3.50 leaves it behind.
        c.execute(f"CREATE VIRTUAL TABLE items_fts USING fts5({schema.FTS_FIELDS})")
        for i in ids:
            rowid, columns, _ = keyword_columns(c, i)
            c.execute("INSERT INTO items_fts (rowid, item_id, title, body, extracted, summary, tags) VALUES (?, ?, ?, ?, ?, ?, ?)",
                      (rowid, i, *columns))
        c.execute("DELETE FROM item_words")
    init_db()
    with connect() as c:
        assert db._contentless(c) == schema.CONTENTLESS
        assert c.execute("SELECT count(*) FROM item_words").fetchone()[0] == len(ids)
    rebuild_vocab()
    with connect() as c:
        assert sorted(map(tuple, c.execute("SELECT word, n FROM vocab"))) == vocab
    hit = client.get("/api/items", params={"q": "quinces", "semantic": "false"}).json()["items"][0]
    assert hit["id"] == item and "\ue000quinces\ue001" in hit["snippet"]
    client.patch(f"/api/items/{item}", json={"body_html": "<p>Stew the medlars</p>"})
    assert item not in [i["id"] for i in client.get("/api/items", params={"q": "simmer", "semantic": "false"}).json()["items"]]
    with connect() as c:
        assert not c.execute("SELECT 1 FROM vocab WHERE word = 'simmer'").fetchone()


def test_snapshots_keep_every_item_but_not_what_restore_rebuilds(client, tmp_path):
    import sqlite3

    from app.backup import strip_rebuildable
    from app.config import get_settings

    client.post("/api/items", json={"title": "Snapshot heron", "body_html": "<p>wading birds</p>"})
    src = sqlite3.connect(get_settings().db_path)
    dst = sqlite3.connect(tmp_path / "snap.db")
    src.backup(dst)
    items = src.execute("SELECT count(*) FROM items").fetchone()[0]
    src.close()
    strip_rebuildable(dst)
    assert dst.execute("SELECT count(*) FROM items").fetchone()[0] == items > 0
    for table in ("items_fts", "item_words", "vocab", "chunks"):
        assert dst.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0, table
    assert not dst.execute("SELECT 1 FROM kv WHERE key = 'keyword_index_version'").fetchone()
    assert not dst.execute("SELECT 1 FROM jobs WHERE status = 'done'").fetchone()
    dst.close()


def test_long_extracted_text_is_stored_compressed_and_reads_back_everywhere(client):
    from app import items
    from app.db import connect, pack_old_texts, transaction

    text = "Boiler service report. The heat exchanger was descaled and the flue checked. " * 20
    ids = [client.post("/api/items", json={"title": f"Report {n}", "body_html": ""}).json()["id"] for n in range(2)]
    with transaction() as c:
        c.execute("UPDATE items SET extracted_text = packtext(?) WHERE id = ?", (text, ids[0]))
        # Stored before packing: plain text, which reads the same and is packed by the job.
        c.execute("UPDATE items SET extracted_text = ? WHERE id = ?", (text.replace("Boiler", "Kettle"), ids[1]))
        for i in ids:
            items.reindex(c, i)
    with connect() as c:
        stored = dict(c.execute("SELECT id, extracted_text FROM items WHERE id IN (?, ?)", ids).fetchall())
    assert isinstance(stored[ids[0]], bytes) and len(stored[ids[0]]) < len(text) / 4
    assert isinstance(stored[ids[1]], str)

    assert client.get(f"/api/items/{ids[0]}").json()["extracted_text"] == text
    hits = client.get("/api/items", params={"q": "descaled exchanger"}).json()["items"]
    assert {h["id"] for h in hits} == set(ids)
    assert all(h["preview"].startswith(("Boiler service", "Kettle service")) for h in hits)

    assert pack_old_texts() >= 1
    with connect() as c:
        assert isinstance(c.execute("SELECT extracted_text FROM items WHERE id = ?", (ids[1],)).fetchone()[0], bytes)
    assert client.get(f"/api/items/{ids[1]}").json()["extracted_text"] == text.replace("Boiler", "Kettle")


def test_kept_documents_are_nudged_only_where_email_is_most_of_the_library(client, monkeypatch):
    from app.db import connect, transaction
    from app.search import ranking

    monkeypatch.setattr(ranking, "EMAIL_SHARE_EVERY", -1)
    ids = [client.post("/api/items", json={"title": f"Note {n}", "body_html": ""}).json()["id"] for n in range(8)]
    with connect() as c:
        assert ranking.kept_bonus(c) == 0
    with transaction() as c:
        c.executemany("UPDATE items SET source = 'gmail' WHERE id = ?", [(i,) for i in ids[:2]])
    with connect() as c:
        assert ranking.kept_bonus(c) == 0
    with transaction() as c:
        c.execute("UPDATE items SET source = 'gmail'")
        c.execute("UPDATE items SET source = 'manual' WHERE id = ?", (ids[0],))
    with connect() as c:
        assert ranking.kept_bonus(c) > 0.002


def test_a_match_only_in_tags_shows_the_notes_own_words_not_its_tags(client):
    client.post("/api/items", json={"title": "Ferry times", "body_html": "<p>Leaves Portsmouth at nine.</p>",
                                    "tags": ["quokkatrip"]})
    hit = next(i for i in search(client, "quokkatrip")["items"] if i["title"] == "Ferry times")
    assert not hit.get("snippet") or "quokkatrip" not in hit["snippet"]


def test_a_word_list_marked_out_of_date_is_read_again_even_when_it_is_the_same_length(client):
    from app.db import transaction
    from app.search.vocabulary import vocabulary

    client.post("/api/items", json={"title": "Trampoline", "body_html": ""})
    assert vocabulary().refresh_if_grown()[0] == ["trampoline"]
    with transaction() as c:
        c.execute("UPDATE vocab SET word = 'conservatory'")
    vocabulary().reset()
    assert vocabulary().refresh_if_grown()[0] == ["conservatory"]


def mail(client, title, body, day, sender="Someone"):
    from app.db import transaction

    id_ = note(client, title, body)
    with transaction() as c:
        c.execute("UPDATE items SET source = 'gmail', created_at = ?, updated_at = ? WHERE id = ?", (f"{day}T09:00:00+00:00",) * 2 + (id_,))
        c.execute("INSERT INTO gmail_messages (id, thread_id, item_id, sender, sent_at) VALUES (?, ?, ?, ?, ?)", (id_, id_, id_, sender, day))
    return id_


def test_emails_come_newest_first_among_everything_else(client):
    old = mail(client, "Zephyrshop", "Zephyrshop zephyrshop zephyrshop", "2019-03-01")
    middle = mail(client, "Your Zephyrshop order", "On its way", "2023-05-01")
    new = mail(client, "Delivered today", "Your parcel from Zephyrshop was left with a neighbour, with a card.", "2026-12-20", "Zephyrshop")
    kept = note(client, "Zephyrshop returns", "How to send things back to Zephyrshop.")
    found = ids(client, "zephyrshop")
    assert [i for i in found if i != kept] == [new, middle, old]
    # A note keeps the place its relevance gives it.
    assert found.index(kept) == 0
    # Opening an old one doesn't put it above newer ones.
    client.post("/api/search/opened", json={"q": "zephyrshop", "item_id": old})
    assert [i for i in ids(client, "zephyrshop") if i != kept] == [new, middle, old]
    assert ids(client, "zephyrshop", sort="oldest")[0] == old


def test_the_newest_email_is_found_among_more_matches_than_are_ranked(client, monkeypatch):
    from app.search import ranking

    monkeypatch.setattr(ranking, "FUSION_DEPTH", 3)
    for n in range(6):
        mail(client, "Quibblemart", "Quibblemart quibblemart", f"2018-01-0{n + 1}")
    new = mail(client, "Parcel news", "A long letter about many things, with one mention of Quibblemart near its end.", "2026-12-01")
    assert ids(client, "quibblemart", limit=7)[-1] == new
    about = mail(client, "Order 51", "Thank you for shopping with Quibblemart.", "2026-11-01", "Quibblemart")
    assert ids(client, "quibblemart", limit=1) == [about]


def test_emails_from_or_about_it_come_before_those_that_only_mention_it(client):
    linked = mail(client, "Your receipt", "Picture at https://images.wobblezonaws.com/logo", "2026-12-24")
    mentioned = mail(client, "Winter news", "Someone bought a tent from Wobblezon.", "2026-12-23")
    sent = mail(client, "Your parcel is on its way", "Wobblezon will bring it tomorrow.", "2026-12-01", "Wobblezon.example")
    older = mail(client, "Your Wobblezon order", "Thank you", "2025-01-01")
    assert ids(client, "wobblezon") == [sent, older, mentioned, linked]
    # The same while the word is being typed.
    assert ids(client, "wobblez")[:2] == [sent, older]


def test_a_whole_subject_or_a_month_goes_before_newer_emails(client):
    asked = mail(client, "Snorkel hire confirmation", "See you there", "2020-06-01")
    mail(client, "Re: about the snorkel hire", "The confirmation is in the other one", "2025-06-01")
    assert ids(client, "snorkel hire confirmation")[0] == asked


def test_ask_still_gets_the_best_matches(client):
    from app import listing

    best = mail(client, "Vortigan invoice", "Vortigan vortigan", "2019-03-01")
    mail(client, "Weekly news", "Among a great many other things that happened, someone mentioned Vortigan once.", "2026-12-20")
    assert listing.list_items(q="vortigan")["items"][0]["id"] == best


def test_a_receipt_takes_its_place_among_the_emails_by_date(client):
    from app.db import transaction

    receipt = note(client, "Fizzlemart", "Fizzlemart fizzlemart")
    with transaction() as c:
        c.execute("UPDATE items SET source = 'receipt', created_at = '2011-11-08T09:00:00+00:00' WHERE id = ?", (receipt,))
    order = mail(client, "Your order", "Thank you for shopping at Fizzlemart, we hope to see you again.", "2026-12-20", "Fizzlemart")
    assert ids(client, "fizzlemart") == [order, receipt]


def test_a_shop_comes_before_others_with_a_longer_name_only_while_it_still_writes(client):
    from datetime import UTC, datetime, timedelta

    def ago(days):
        return (datetime.now(UTC) - timedelta(days=days)).date().isoformat()

    shop = mail(client, "Your parcel", "Thanks from Drizzlemart", ago(30), "Drizzlemart.co.uk")
    hosting = mail(client, "Invoice", "Thanks from Drizzlemart", ago(2), "Drizzlemart Web Services")
    before = mail(client, "Welcome", "Thanks from Drizzlemart", ago(800), "Drizzlemart")
    assert ids(client, "drizzlemart") == [shop, hosting, before]


def test_a_year_in_a_search_puts_emails_from_it_first(client):
    then = mail(client, "Grommet insurance", "Renewed. Reference 2024 for you.", "2024-06-01")
    mail(client, "Grommet insurance", "Renewed, as in 2024.", "2026-06-01")
    assert ids(client, "grommet insurance 2024")[0] == then


def test_a_name_and_a_year_finds_the_emails_from_it_that_year(client):
    mail(client, "News", "A Plinkmart shop opened in 2019.", "2019-12-20")
    sent = mail(client, "Your parcel", "Plinkmart, 2019", "2019-03-01", "Plinkmart.co.uk")
    assert ids(client, "plinkmart 2019")[0] == sent


def test_several_words_and_a_year_put_the_best_match_from_it_first(client):
    best = mail(client, "Flugel service invoice 2024", "Flugel service invoice", "2024-02-01")
    mail(client, "Round-up", "In 2024 much happened. " + "Many other words. " * 20 + "An invoice for a service of the flugel.", "2024-11-01")
    assert ids(client, "flugel invoice service 2024")[0] == best
