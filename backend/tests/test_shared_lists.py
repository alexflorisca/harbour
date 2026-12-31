"""Lists shared between people: both see and change the same tasks, and nothing else in either library shows."""

import uuid
from datetime import date, timedelta

import pytest
from test_accounts import OWNER, server, sign_in  # noqa: F401

SAM = "sam@example.com"
TODAY = date.today().isoformat()


@pytest.fixture
def home(server):  # noqa: F811
    """The owner and Sam, both signed in."""
    owner, sam = server(), server()
    sign_in(owner, "g-owner", OWNER)
    owner.post("/api/accounts/invites", json={"email": SAM})
    sign_in(sam, "g-sam", SAM)
    return owner, sam


def add(client, text, list=None, **more):
    made = client.post("/api/tasks", json={"text": text, "list": list, **more})
    assert made.status_code == 201, made.text
    return made.json()


def texts(client, **params):
    return [t["text"] for t in client.get("/api/tasks", params=params).json()]


def share(client, list, email):
    return client.post("/api/tasks/lists/share", json={"list": list, "email": email})


def lists(client):
    return {l["name"]: l for l in client.get("/api/tasks/lists").json()}


def test_both_add_to_and_tick_off_the_same_list(home):
    owner, sam = home
    milk = add(owner, "Milk", "Shopping")
    assert share(owner, "Shopping", SAM).status_code == 204
    # Typed as a #list, it goes to the shared one.
    add(sam, "Eggs #shopping", quick=True)
    assert set(texts(owner, list="Shopping")) == set(texts(sam, list="shopping")) == {"Milk", "Eggs"}

    assert sam.patch(f"/api/tasks/{milk['id']}", json={"done": True}).json()["done"] is True
    assert texts(owner) == texts(sam) == ["Eggs"]
    assert texts(owner, done=True) == texts(sam, done=True) == ["Milk"]
    sam.post(f"/api/tasks/{milk['id']}/untick", json={"due": None})
    assert set(texts(owner)) == {"Milk", "Eggs"}
    assert sam.delete(f"/api/tasks/{milk['id']}").status_code == 204
    assert texts(owner) == ["Eggs"]

    assert lists(owner)["Shopping"] == {"name": "Shopping", "open": 1, "shared_with": ["Sam"], "shared_by": None, "shopping": True}
    assert lists(sam)["Shopping"] == {"name": "Shopping", "open": 1, "shared_with": [], "shared_by": "Owner", "shopping": True}


def test_everything_else_stays_private(home):
    owner, sam = home
    note = owner.post("/api/items", json={"title": "Private note", "body_html": "<p>secret</p>"}).json()
    shared = add(owner, "Paint", "House", item_id=note["id"], link="https://mail.google.com/mail/u/0/#all/18c1", link_title="Colours")
    secret = add(owner, "Buy Sam a present", "Gifts", due=TODAY)
    add(sam, "Sam's own thing")
    share(owner, "House", SAM)

    seen = sam.get("/api/tasks").json()
    assert {t["text"] for t in seen} == {"Paint", "Sam's own thing"}
    paint = next(t for t in seen if t["text"] == "Paint")
    assert (paint["item_id"], paint["item_title"], paint["shared_by"]) == (None, None, "Owner")
    assert (paint["link"], paint["link_title"]) == (None, None)
    assert "Gifts" not in lists(sam)
    assert texts(owner) == ["Buy Sam a present", "Paint"]

    # Nothing about a task off the shared list can be read or changed by its id, whichever way it is tried.
    hidden = f"/api/tasks/{secret['id']}"
    assert sam.patch(hidden, json={"text": "Seen"}).status_code == 404
    assert sam.post(f"{hidden}/untick", json={"due": None}).status_code == 404
    sam.delete(hidden)
    assert sam.post("/api/tasks", json={"id": secret["id"], "text": "x", "list": "House"}).status_code == 404
    assert sam.post("/api/tasks", json={"text": "x", "parent_id": secret["id"]}).status_code == 404
    assert sam.patch(f"/api/tasks/{shared['id']}", json={"parent_id": secret["id"]}).status_code == 400
    # Nor can a task be taken off the list, out of the reach of the person whose it is or into their other lists.
    assert sam.patch(f"/api/tasks/{shared['id']}", json={"list": "Gifts"}).status_code == 400
    assert "Buy Sam a present" in texts(owner) and "Paint" in texts(owner, list="House")
    for page in ("/api/brief", "/api/stats", f"/api/calendar/days?start={TODAY}&days=1"):
        assert "present" not in sam.get(page).text


def test_a_shared_task_shows_wherever_tasks_do(home):
    from app import accounts, records, reminders, tenant

    owner, sam = home
    add(owner, "Bins out", "House", due=TODAY)
    add(owner, "Dentist", "Mine", due=TODAY)
    share(owner, "House", SAM)
    assert [t["text"] for t in sam.get("/api/brief").json()["tasks"]] == ["Bins out"]
    assert sam.get("/api/stats").json()["tasks_due"] == 1
    with tenant.use(accounts.get_user("g-sam")):
        assert [r["title"] for r in records._tasks([])] == ["Bins out"]
        assert "Bins out" in reminders.ics() and "Dentist" not in reminders.ics()


def test_unsharing_leaving_and_removing_someone_end_it(home):
    owner, sam = home
    milk = add(owner, "Milk", "Shopping")

    share(owner, "Shopping", SAM)
    owner.post("/api/tasks/lists/unshare", json={"list": "Shopping", "email": SAM})
    assert texts(sam) == [] and sam.patch(f"/api/tasks/{milk['id']}", json={"done": True}).status_code == 404

    share(owner, "Shopping", SAM)
    assert sam.post("/api/tasks/lists/leave", json={"list": "Shopping"}).status_code == 204
    assert texts(sam) == [] and texts(owner) == ["Milk"]

    share(owner, "Shopping", SAM)
    owner.delete("/api/accounts/users/g-sam")
    owner.post("/api/accounts/invites", json={"email": SAM})
    sign_in(sam, "g-sam", SAM)
    assert texts(sam) == []


def test_two_lists_of_the_same_name_are_told_apart(home):
    owner, sam = home
    add(owner, "Milk", "Shopping")
    own = add(sam, "Surprise cake", "Shopping")
    share(owner, "Shopping", SAM)
    assert set(lists(sam)) == {"Shopping", "Shopping · Owner"}
    # Their own list keeps its name, so what they add to it isn't suddenly seen by someone else.
    add(sam, "Candles #shopping", quick=True)
    add(sam, "Bread #Shopping · Owner", quick=True)
    assert set(texts(owner)) == {"Milk", "Bread"}
    assert set(texts(sam, list="Shopping")) == {"Surprise cake", "Candles"}
    # Moving one across would show it to the other person.
    assert sam.patch(f"/api/tasks/{own['id']}", json={"list": "Shopping · Owner"}).status_code == 400


def test_a_repeating_task_both_tick_moves_on_once(home):
    owner, sam = home
    bins = add(owner, "Bins", "House", due=TODAY, repeat="1w")
    share(owner, "House", SAM)
    tick = {"done": True, "due_was": TODAY}
    owner.patch(f"/api/tasks/{bins['id']}", json=tick)
    again = sam.patch(f"/api/tasks/{bins['id']}", json=tick).json()
    assert again["due"] == (date.today() + timedelta(weeks=1)).isoformat()
    assert texts(owner, done=True) == ["Bins"]


def test_a_shared_list_stays_when_everything_on_it_is_cleared(home):
    owner, sam = home
    milk = add(owner, "Milk", "Shopping")
    share(owner, "Shopping", SAM)
    sam.patch(f"/api/tasks/{milk['id']}", json={"done": True})
    # Clearing is for one's own tasks.
    assert sam.post("/api/tasks/clear-done").json() == {"deleted": 0}
    assert owner.post("/api/tasks/clear-done").json() == {"deleted": 1}
    assert lists(owner)["Shopping"]["open"] == lists(sam)["Shopping"]["open"] == 0
    add(sam, "Eggs", "Shopping", id=uuid.uuid4().hex)
    assert texts(owner) == ["Eggs"]


def test_who_can_be_shared_with(home, server):  # noqa: F811
    owner, sam = home
    kim = server()
    # Sharing with someone who isn't here yet invites them, and the list is waiting when they arrive.
    add(owner, "Milk", "Shopping")
    assert share(owner, "Shopping", "Kim@Example.com").status_code == 204
    [_, waiting] = owner.get("/api/tasks/lists/people", params={"list": "Shopping"}).json()
    assert (waiting["email"], waiting["joined"], waiting["shared"]) == ("kim@example.com", False, True)
    assert sign_in(kim, "g-kim", "kim@example.com").status_code == 307
    assert texts(kim) == ["Milk"]

    # Only the owner may invite, and others aren't told who else uses this Harbour.
    assert share(sam, "Football", "stranger@example.com").status_code == 400
    assert [p["email"] for p in sam.get("/api/tasks/lists/people", params={"list": "Football"}).json()] == [OWNER]
    # A list someone shared isn't theirs to pass on.
    assert share(kim, "Shopping", SAM).status_code == 400
    assert share(owner, "Shopping", OWNER).status_code == 400


def test_a_new_address_keeps_the_lists(home):
    owner, sam = home
    add(owner, "Milk", "Shopping")
    share(owner, "Shopping", SAM)
    owner.post("/api/accounts/invites", json={"email": "sam.new@example.com"})
    sign_in(sam, "g-sam", "sam.new@example.com")
    assert texts(sam) == ["Milk"]


def test_a_task_with_a_time_alerts_everyone_on_the_list_until_one_ticks_it(home):
    owner, sam = home
    add(owner, "Paint", "House")
    share(owner, "House", SAM)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    plumber = add(sam, "Let the plumber in tomorrow at 3pm #house", quick=True)
    assert (plumber["due"], plumber["time"], plumber["shared_by"]) == (tomorrow, "15:00", "Owner")

    def alerts(client):
        return [(a["title"], a["at"], a["task"]) for a in client.get("/api/alerts").json()["alerts"] if a["kind"] == "task"]

    assert alerts(owner) == alerts(sam) == [("Let the plumber in", f"{tomorrow}T15:00:00", plumber["id"])]
    sam.post("/api/alerts/done", json={"task": plumber["id"], "due": tomorrow})
    assert alerts(owner) == alerts(sam) == []
