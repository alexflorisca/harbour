from datetime import date, timedelta

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path, monkeypatch):
    from app.config import get_settings

    for key, value in {
        "HARBOUR_DATA_DIR": str(tmp_path), "HARBOUR_AI": "off", "HARBOUR_APP_TOKEN": "", "HARBOUR_STORAGE_BACKEND": "local",
        "HARBOUR_TRANSCRIPTION": "local", "HARBOUR_LAYOUT": "off", "HARBOUR_AUTO_TITLES": "off",
        "HARBOUR_PUBLIC_URL": "https://recall.example",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("HARBOUR_LOCAL_STORAGE_PATH", raising=False)
    monkeypatch.delenv("HARBOUR_ENABLEBANKING_APP_ID", raising=False)
    monkeypatch.delenv("HARBOUR_ENABLEBANKING_KEY", raising=False)
    get_settings.cache_clear()
    from app.db import init_db
    from app.main import app

    init_db()
    yield TestClient(app)
    get_settings.cache_clear()


def _account(client, name="Current", balance=None):
    return client.post("/api/finance/accounts", json={"name": name, "balance": balance}).json()["id"]


def _add(account_id, rows):
    from app.modules.finance.backend import ledger

    return ledger.add_transactions(account_id, rows)


def test_categories_guess_and_learn(client):
    from app.modules.finance.backend import categories

    assert categories.guess("CARD PAYMENT TO TESCO STORES 2041", -1200) == "groceries"
    assert categories.guess("UBER *EATS", -2000) == "eating_out"
    assert categories.guess("Uber trip", -900) == "transport"
    assert categories.guess("Toffee Co", -100) == "other"
    assert categories.guess("ACME LTD", 250000) == "income"
    assert categories.merchant_key("CARD PAYMENT TO TESCO STORES 2041 ON 12 DEC") == "tesco stores"

    a = _account(client)
    _add(a, [{"day": "2026-12-01", "amount": -500, "description": "Corner Shop 12"},
             {"day": "2026-12-03", "amount": -700, "description": "CORNER SHOP 99"}])
    first = client.get("/api/finance/transactions").json()
    assert {t["category"] for t in first} == {"other"}
    got = client.put(f"/api/finance/transactions/{first[0]['id']}/category", json={"category": "groceries"}).json()
    assert (got["merchant"], got["moved"]) == ("corner shop", 1)
    _add(a, [{"day": "2026-12-05", "amount": -300, "description": "Corner shop"}])
    assert {t["category"] for t in client.get("/api/finance/transactions").json()} == {"groceries"}
    assert client.put(f"/api/finance/transactions/{first[0]['id']}/category", json={"category": "nope"}).status_code == 422


def test_transactions_are_kept_once_and_transfers_paired(client):
    a, b = _account(client, "Current"), _account(client, "Savings")
    rows = [{"day": "2026-12-01", "amount": -5000, "description": "To savings"}]
    assert _add(a, rows) == 1
    assert _add(a, rows) == 0
    _add(b, [{"day": "2026-12-02", "amount": 5000, "description": "From current"}])
    assert {t["category"] for t in client.get("/api/finance/transactions").json()} == {"transfer"}


def _history(account_id, today: date):
    """Six months of pay on the 25th, rent on the 1st, Netflix on the 15th and a weekly shop."""
    rows = []
    for m in range(6, -1, -1):
        y, mo = divmod(today.month - 1 - m, 12)
        base = date(today.year + y, mo + 1, 1)
        rows += [{"day": base.replace(day=25).isoformat(), "amount": 250000, "description": "ACME LTD SALARY"},
                 {"day": base.replace(day=1).isoformat(), "amount": -95000, "description": "Rent to landlord"},
                 {"day": base.replace(day=15).isoformat(), "amount": -1099, "description": "NETFLIX.COM"}]
    rows = [r for r in rows if r["day"] <= today.isoformat()]
    d = today - timedelta(days=150)
    while d <= today:
        rows.append({"day": d.isoformat(), "amount": -4000 - (d.day % 3) * 300, "description": "TESCO STORES"})
        d += timedelta(days=7)
    _add(account_id, rows)


def test_plan_finds_bills_payday_and_whats_left(client):
    from app.modules.finance.backend import plan

    today = date(2026, 12, 10)
    a = _account(client, balance=120000)
    _history(a, today)
    o = plan.overview(today)
    names = {r["merchant"]: r for r in o["regular"]}
    assert names["netflix.com"]["every"] == "month" and names["netflix.com"]["amount"] == -1099
    assert "rent landlord" in names and names["acme salary"]["incoming"]
    assert "tesco stores" not in names  # a shop isn't a bill unless the amount barely changes
    assert o["payday"] == 25
    assert (o["start"], o["end"]) == ("2026-11-25", "2026-12-24")
    assert o["income"] == 250000
    # Rent (1 Dec) and Netflix (15 Dec) fall in this month.
    assert o["bills"] == 95000 + 1099
    assert [u["merchant"] for u in o["upcoming"]] == ["netflix.com"]
    assert o["spent"] > 0 and o["left"] == o["income"] - o["bills"] - o["spent"]
    assert o["per_day"] == o["left"] // 15
    assert o["categories"][0]["category"] == "groceries" and o["categories"][0]["typical"] > 0
    assert o["net_worth"] == 120000

    client.post("/api/finance/goals", json={"name": "Holiday", "target": 120000, "by_day": "2027-06-01"})
    o2 = plan.overview(today)
    assert o2["set_aside"] == 20000 and o2["left"] == o["left"] - 20000

    client.put("/api/finance/regular", json={"merchant": "netflix.com", "regular": False})
    assert "netflix.com" not in {r["merchant"] for r in plan.overview(today)["regular"]}
    client.patch("/api/finance/plan", json={"payday": 1})
    assert plan.overview(today)["start"] == "2026-12-01"
    client.patch("/api/finance/plan", json={"clear": ["payday"]})
    assert plan.overview(today)["payday"] == 25


def test_period_moves_weekend_paydays_to_friday():
    from app.modules.finance.backend import plan

    # 25 Oct 2026 is a Sunday, so October's pay lands on Friday 23rd.
    assert plan.period(date(2026, 10, 24), 25) == (date(2026, 10, 23), date(2026, 11, 24))
    assert plan.period(date(2026, 10, 22), 25) == (date(2026, 9, 25), date(2026, 10, 22))
    # Pay due on Sunday 1 November came on Friday 30 October, which starts the new month.
    assert plan.period(date(2026, 10, 29), 1) == (date(2026, 10, 1), date(2026, 10, 29))
    assert plan.period(date(2026, 10, 30), 1) == (date(2026, 10, 30), date(2026, 11, 30))
    assert plan.period(date(2026, 10, 31), 1) == (date(2026, 10, 30), date(2026, 11, 30))
    assert plan.period(date(2026, 2, 10), None) == (date(2026, 2, 1), date(2026, 2, 28))


def test_overview_without_data(client):
    o = client.get("/api/finance", params={"today": "2026-12-10"}).json()
    assert o["has_data"] is False and o["bank_sync"] is False and o["left"] == 0


def test_statement_import_csv_and_ofx(client):
    a = _account(client)
    csv_text = ("Account,12345678\n\nDate,Description,Paid out,Paid in,Balance\n"
                "01/12/2026,TESCO STORES,12.50,,100.00\n02/12/2026,ACME SALARY,,2500.00,2600.00\n"
                "02/12/2026,TESCO STORES,12.50,,2587.50\n")
    got = client.post(f"/api/finance/accounts/{a}/statement", files={"file": ("s.csv", csv_text.encode())}).json()
    # The last row on the latest day is the closing balance, so the account needs none typed in.
    assert got == {"found": 3, "added": 3, "balance": 258750}
    assert client.get("/api/finance").json()["accounts"][0]["balance"] == 258750
    again = client.post(f"/api/finance/accounts/{a}/statement", files={"file": ("s.csv", csv_text.encode())}).json()
    assert again["added"] == 0
    amounts = sorted(t["amount"] for t in client.get("/api/finance/transactions").json())
    assert amounts == [-1250, -1250, 250000]

    single = "Date,Name,Amount\n2026-12-03,Pret A Manger,-4.20\n"
    assert client.post(f"/api/finance/accounts/{a}/statement", files={"file": ("m.csv", single.encode())}).json()["added"] == 1

    ofx = ("<OFX><BANKTRANLIST><STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261204120000<TRNAMT>-9.99<FITID>abc1"
           "<NAME>SPOTIFY<MEMO>Monthly</STMTTRN></BANKTRANLIST></OFX>")
    assert client.post(f"/api/finance/accounts/{a}/statement", files={"file": ("s.ofx", ofx.encode())}).json()["added"] == 1
    spotify = client.get("/api/finance/transactions", params={"q": "spotify"}).json()[0]
    assert spotify["category"] == "subscriptions" and spotify["day"] == "2026-12-04"

    bad = client.post(f"/api/finance/accounts/{a}/statement", files={"file": ("x.csv", b"hello,world\n1,2\n")})
    assert bad.status_code == 422


@pytest.fixture
def bank(client, tmp_path, monkeypatch):
    """A pretend Enable Banking that checks each request's signature."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = tmp_path / "eb.pem"
    pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                      serialization.NoEncryption()))
    monkeypatch.setenv("HARBOUR_ENABLEBANKING_APP_ID", "app-123")
    monkeypatch.setenv("HARBOUR_ENABLEBANKING_KEY", str(pem))
    calls = []
    today = date.today()

    def fake(method, url, headers=None, params=None, json=None, timeout=None):
        token = headers["Authorization"].removeprefix("Bearer ")
        assert jwt.get_unverified_header(token)["kid"] == "app-123"
        jwt.decode(token, key.public_key(), algorithms=["RS256"], audience="api.enablebanking.com")
        path = url.removeprefix("https://api.enablebanking.com")
        calls.append((method, path, params, json))
        req = httpx.Request(method, url)
        if path == "/auth":
            assert json["redirect_url"] == "https://recall.example/api/finance/bank/callback"
            return httpx.Response(200, json={"url": "https://bank.example/approve", "authorization_id": "x"}, request=req)
        if path == "/sessions":
            return httpx.Response(200, json={"session_id": "sess-1", "aspsp": {"name": "Monzo", "country": "GB"},
                                             "access": {"valid_until": "2099-01-01T00:00:00+00:00"},
                                             "accounts": [{"uid": "acc-uid", "name": "Personal", "currency": "GBP",
                                                           "account_id": {"iban": "GB00MONZ12345678"},
                                                           "identification_hash": "hash-1"}]}, request=req)
        if path.endswith("/balances"):
            return httpx.Response(200, json={"balances": [
                {"balance_type": "ITAV", "balance_amount": {"amount": "999.00", "currency": "GBP"}},
                {"balance_type": "CLBD", "balance_amount": {"amount": "1234.56", "currency": "GBP"}}]}, request=req)
        if path.endswith("/transactions"):
            if not params.get("continuation_key"):
                return httpx.Response(200, json={"continuation_key": "page2", "transactions": [
                    {"entry_reference": "t1", "transaction_amount": {"amount": "12.30", "currency": "GBP"},
                     "credit_debit_indicator": "DBIT", "status": "BOOK", "booking_date": today.isoformat(),
                     "creditor": {"name": "Pret A Manger"}, "remittance_information": ["PRET A MANGER LONDON"]}]},
                    request=req)
            return httpx.Response(200, json={"transactions": [
                {"transaction_amount": {"amount": "5.00", "currency": "GBP"}, "credit_debit_indicator": "DBIT",
                 "status": "PDNG", "booking_date": today.isoformat(), "remittance_information": ["TFL TRAVEL"]}]},
                request=req)
        if method == "DELETE":
            return httpx.Response(200, json={}, request=req)
        return httpx.Response(404, json={"message": "unknown"}, request=req)

    monkeypatch.setattr(httpx, "request", fake)
    return calls


def test_connecting_a_bank(client, bank):
    assert client.get("/api/finance").json()["bank_sync"] is True
    url = client.post("/api/finance/connect", json={"bank": "Monzo", "country": "GB"}).json()["url"]
    assert url == "https://bank.example/approve"
    state = next(j for m, p, _, j in bank if p == "/auth")["state"]

    refused = client.get("/api/finance/bank/callback", params={"state": "forged", "code": "c"})
    assert refused.status_code == 400 and "expired" in refused.text

    done = client.get("/api/finance/bank/callback", params={"state": state, "code": "c"}, follow_redirects=False)
    assert done.status_code == 303 and done.headers["location"] == "/money?bank=connected"
    # The state works once.
    assert client.get("/api/finance/bank/callback", params={"state": state, "code": "c"}).status_code == 400

    o = client.get("/api/finance").json()
    [acct] = o["accounts"]
    assert acct["name"] == "Personal" and acct["balance"] == 123456 and acct["iban_tail"] == "5678"
    assert acct["bank"] == "Monzo" and o["links"][0]["status"] == "active"
    txs = client.get("/api/finance/transactions").json()
    assert sorted((t["amount"], t["category"], t["pending"]) for t in txs) == [(-1230, "eating_out", 0),
                                                                             (-500, "transport", 1)]
    # Syncing again keeps one copy of each, and the pending one is replaced rather than doubled.
    client.post(f"/api/finance/links/{o['links'][0]['id']}/sync")
    assert len(client.get("/api/finance/transactions").json()) == 2

    assert client.delete(f"/api/finance/links/{o['links'][0]['id']}").status_code == 204
    assert ("DELETE", "/sessions/sess-1", None, None) in bank
    after = client.get("/api/finance").json()
    assert after["links"] == [] and len(after["accounts"]) == 1


def test_what_was_said_about_a_pending_payment_stays_once_it_is_booked(client):
    from app.modules.finance.backend import ledger

    account = client.post("/api/finance/accounts", json={"name": "Everyday", "currency": "GBP"}).json()["id"]
    today = date.today().isoformat()
    row = {"day": today, "amount": -500, "description": "TFL TRAVEL"}
    ledger.add_transactions(account, [{**row, "external_id": "booked"}, {**row, "amount": -700, "external_id": "other"}])
    ledger.carry_over(account, [{"day": today, "amount": -500, "category": "fun", "category_by": "me", "note": "The zoo",
                                "receipt_id": None}])
    found = {t["amount"]: (t["category"], t["note"]) for t in client.get("/api/finance/transactions").json()}
    assert found[-500] == ("fun", "The zoo") and found[-700][1] == ""


def test_open_banking_is_synced_every_six_hours(client, bank):
    from app.modules.finance.backend import sync

    assert sync.tick() is False  # nothing connected yet
    client.post("/api/finance/connect", json={"bank": "Monzo"})
    state = next(j for m, p, _, j in bank if p == "/auth")["state"]
    client.get("/api/finance/bank/callback", params={"state": state, "code": "c"}, follow_redirects=False)
    assert sync.tick() is False  # synced as it connected
    from app.db import kv_set, transaction

    with transaction() as c:
        c.execute("UPDATE fin_links SET last_synced_at = '2020-01-01T00:00:00+00:00'")
    kv_set("finance_synced_at", None)
    assert sync.tick() is True
    sync.sync_all()
    assert sync.tick() is False


@pytest.fixture
def starling_api(client, monkeypatch):
    """A pretend Starling API holding one account with a Space."""
    calls = []
    today = date.today()
    feed = [
        {"feedItemUid": "f1", "amount": {"currency": "GBP", "minorUnits": 1250}, "direction": "OUT", "status": "SETTLED",
         "transactionTime": f"{today.isoformat()}T09:00:00.000Z", "counterPartyName": "Tesco", "reference": "TESCO STORES 2041",
         "spendingCategory": "GROCERIES", "source": "MASTER_CARD"},
        {"feedItemUid": "f2", "amount": {"currency": "GBP", "minorUnits": 4000}, "direction": "OUT", "status": "SETTLED",
         "transactionTime": f"{today.isoformat()}T10:00:00.000Z", "counterPartyName": "Holiday", "reference": "",
         "spendingCategory": "SAVING", "source": "INTERNAL_TRANSFER", "counterPartyType": "CATEGORY"},
        {"feedItemUid": "f3", "amount": {"currency": "GBP", "minorUnits": 2599}, "direction": "OUT", "status": "PENDING",
         "transactionTime": f"{today.isoformat()}T11:00:00.000Z", "counterPartyName": "Zzyzx Bistro", "reference": "",
         "spendingCategory": "EATING_OUT", "source": "MASTER_CARD"},
        {"feedItemUid": "f4", "amount": {"currency": "GBP", "minorUnits": 999}, "direction": "OUT", "status": "DECLINED",
         "transactionTime": f"{today.isoformat()}T12:00:00.000Z", "counterPartyName": "Nope", "source": "MASTER_CARD"},
        {"feedItemUid": "f5", "amount": {"currency": "GBP", "minorUnits": 300000}, "direction": "IN", "status": "SETTLED",
         "transactionTime": f"{today.isoformat()}T00:30:00.000Z", "counterPartyName": "ACME LTD", "reference": "SALARY",
         "spendingCategory": "INCOME", "source": "FASTER_PAYMENTS_IN"},
    ]

    def fake(method, url, headers=None, params=None, timeout=None, **_):
        calls.append((url, params))
        req = httpx.Request(method, url)
        if headers["Authorization"] != "Bearer good-token-0123456789abcdef":
            return httpx.Response(403, json={"error": "invalid_token"}, request=req)
        path = url.removeprefix("https://api.starlingbank.com/api/v2")
        if path == "/accounts":
            return httpx.Response(200, json={"accounts": [{"accountUid": "acc1", "accountType": "PRIMARY",
                                                           "defaultCategory": "cat1", "currency": "GBP", "name": "Personal"}]},
                                  request=req)
        if path == "/account/acc1/spaces":
            return httpx.Response(200, json={"savingsGoals": [{"savingsGoalUid": "sg1", "name": "Holiday", "state": "ACTIVE",
                                                               "totalSaved": {"currency": "GBP", "minorUnits": 54000}}]},
                                  request=req)
        if path == "/accounts/acc1/balance":
            return httpx.Response(200, json={"effectiveBalance": {"currency": "GBP", "minorUnits": 123456},
                                             "clearedBalance": {"currency": "GBP", "minorUnits": 125000}}, request=req)
        if path == "/feed/account/acc1/category/cat1/transactions-between":
            lo, hi = params["minTransactionTimestamp"][:10], params["maxTransactionTimestamp"][:10]
            return httpx.Response(200, json={"feedItems": [f for f in feed if lo <= f["transactionTime"][:10] < hi]},
                                  request=req)
        if path == "/accounts/acc1/identifiers":
            if "deny ids" in calls:
                return httpx.Response(403, json={"error": "insufficient_scope"}, request=req)
            return httpx.Response(200, json={"accountIdentifier": "12345678", "bankIdentifier": "608371",
                                             "iban": "GB50SRLG60837112345678", "bic": "SRLGGB2L"}, request=req)
        return httpx.Response(404, json={}, request=req)

    monkeypatch.setattr(httpx, "request", fake)
    return calls


def test_connecting_starling(client, starling_api):
    bad = client.post("/api/finance/banks/starling/token", json={"token": "wrong-token-0123456789abcdef"})
    assert bad.status_code == 400 and "token" in bad.json()["detail"]

    got = client.post("/api/finance/banks/starling/token", json={"token": "good-token-0123456789abcdef"}).json()
    assert got["added"] == 4
    o = client.get("/api/finance").json()
    assert [(a["name"], a["kind"], a["balance"]) for a in o["accounts"]] == [("Personal", "current", 123456),
                                                                             ("Holiday", "savings", 54000)]
    assert o["links"][0]["provider"] == "starling" and o["links"][0]["aspsp"] == "Starling Bank"
    txs = {t["payee"]: t for t in client.get("/api/finance/transactions").json()}
    assert set(txs) == {"Tesco", "Holiday", "Zzyzx Bistro", "ACME LTD"}  # declined left out
    assert txs["Tesco"]["category"] == "groceries" and txs["Tesco"]["description"] == "TESCO STORES 2041"
    assert txs["Holiday"]["category"] == "savings"  # into a Space: set aside, not spent
    assert txs["Zzyzx Bistro"]["category"] == "eating_out" and txs["Zzyzx Bistro"]["pending"] == 1
    assert txs["ACME LTD"]["category"] == "income" and txs["ACME LTD"]["amount"] == 300000
    # The first sync asks for two years, a window at a time.
    windows = [p for u, p in starling_api if u.endswith("transactions-between")]
    assert len(windows) > 8 and windows[0]["minTransactionTimestamp"] < (date.today() - timedelta(days=700)).isoformat()

    # Syncing again adds nothing, and the spent figure leaves out the Space and the pay.
    assert client.post(f"/api/finance/links/{o['links'][0]['id']}/sync").json()["added"] == 0
    assert len(client.get("/api/finance/transactions").json()) == 4
    assert client.get("/api/finance").json()["spent"] == 1250 + 2599

    # What's left comes from Personal's balance; the Space is reserved, and moving money into it isn't spendable.
    o = client.get("/api/finance").json()
    assert o["basis"] == "balance" and o["in_hand"] == 123456 and o["in_hand_from"] == ["Personal"]
    assert o["reserved"] == 54000
    assert o["left"] == 123456 - o["bills_to_come"] - o["still_to_set_aside"]

    # Pasting a token again reuses the connection and its accounts.
    client.post("/api/finance/banks/starling/token", json={"token": "good-token-0123456789abcdef"})
    again = client.get("/api/finance").json()
    assert len(again["links"]) == 1 and len(again["accounts"]) == 2

    assert client.delete(f"/api/finance/links/{o['links'][0]['id']}").status_code == 204
    assert client.get("/api/finance").json()["links"] == []


def test_starling_is_synced_hourly_without_open_banking(client, starling_api):
    from app.modules.finance.backend import sync

    client.post("/api/finance/banks/starling/token", json={"token": "good-token-0123456789abcdef"})
    assert sync.tick() is False  # just synced while connecting
    from app.db import kv_set, transaction

    with transaction() as c:
        c.execute("UPDATE fin_links SET last_synced_at = '2020-01-01T00:00:00+00:00'")
    kv_set("finance_synced_at", None)
    assert sync.tick() is True


def test_pay_at_month_end_and_bills_twice_a_month(client):
    from app.modules.finance.backend import plan

    today = date(2026, 12, 15)
    a = _account(client)
    rows = []
    pay_days = ["2026-06-30", "2026-07-31", "2026-08-28", "2026-09-30", "2026-10-30", "2026-11-27"]
    for n, d in enumerate(pay_days):
        rows.append({"day": d, "amount": 200000 + n * 5000, "description": "OAKFIELD LEARNING"})
    # Expenses from the same employer on odd days don't break the pattern.
    rows += [{"day": "2026-08-12", "amount": 4500, "description": "OAKFIELD LEARNING"},
             {"day": "2026-10-03", "amount": 2000, "description": "OAKFIELD LEARNING"},
             # A large one a few days after payday (back pay, say) is still not a second month's pay.
             {"day": "2026-12-05", "amount": 175000, "description": "OAKFIELD LEARNING"},
             {"day": "2026-12-14", "amount": 1200, "description": "OAKFIELD LEARNING"}]
    for m in range(7, 13):
        rows += [{"day": f"2026-{m:02d}-04", "amount": -2500, "description": "EE"},
                 {"day": f"2026-{m:02d}-20", "amount": -1200, "description": "EE"}]
        if m <= 11:
            rows.append({"day": f"2026-{m:02d}-09", "amount": -1099 if m < 11 else -1299, "description": "Netflix"})
    _add(a, rows)
    o = plan.overview(today)
    regular = {(r["merchant"], r["amount"]): r for r in o["regular"]}
    pay = next(r for r in o["regular"] if r["incoming"])
    assert pay["name"] == "Oakfield Learning" and pay["every"] == "month" and pay["next"] == "2026-12-29"
    assert o["payday"] == 29 and o["start"] == "2026-11-27"
    assert {("ee", -2500), ("ee", -1200)} <= set(regular)
    assert regular[("netflix", -1299)]["was"] == -1099
    assert o["subscriptions_monthly"] == 1299


def test_unsure_places_are_asked_about_once(client):
    from app.modules.finance.backend import plan

    a = _account(client)
    today = date.today()
    _add(a, [{"day": (today - timedelta(days=n)).isoformat(), "amount": -50000 - n, "payee": "Sam Lee & Alex Ray",
              "description": "Joint"} for n in range(3)] +
         [{"day": today.isoformat(), "amount": -900, "payee": "Mystery Ltd", "description": "x"}])
    unsure = plan.overview(today)["unsure"]
    assert [u["name"] for u in unsure] == ["Sam Lee & Alex Ray", "Mystery Ltd"]
    assert unsure[0]["count"] == 3 and unsure[0]["suggest"][0] == "transfer"
    got = client.post("/api/finance/places", json={"merchant": unsure[0]["merchant"],
                                                     "transaction_id": unsure[0]["transaction_id"], "category": "transfer"})
    assert got.json()["moved"] == 2
    client.post("/api/finance/places", json={"merchant": unsure[1]["merchant"], "transaction_id": unsure[1]["transaction_id"],
                                             "category": "other"})
    assert plan.overview(today)["unsure"] == []
    assert plan.overview(today)["spent"] == 900  # the joint account is no longer spending
    # New payments to the joint account are known straight away.
    _add(a, [{"day": today.isoformat(), "amount": -40000, "payee": "Sam Lee & Alex Ray", "description": "Joint 2"}])
    assert {t["category"] for t in client.get("/api/finance/transactions", params={"q": "Joint"}).json()} == {"transfer"}


def test_older_guesses_are_brought_up_to_date(client):
    from app.db import kv_set, transaction
    from app.modules.finance.backend import ledger

    a = _account(client)
    _add(a, [{"day": "2026-12-01", "amount": -5000, "payee": "Olu Osteopath", "description": "x"},
             {"day": "2026-12-01", "amount": -100, "payee": "Somewhere", "description": "y"}])
    with transaction() as c:
        c.execute("UPDATE fin_transactions SET category = 'other'")
    kv_set("finance_guess_version", "1")
    assert ledger.reguess() == 1
    assert ledger.reguess() == 0
    assert sorted(t["category"] for t in client.get("/api/finance/transactions").json()) == ["health", "other"]


def test_names_keep_initials_but_not_shouty_words():
    from app.modules.finance.backend import categories as cats

    assert cats.tidy("EE LIMITED") == "EE Limited"
    assert cats.tidy("ee") == "EE"
    assert cats.tidy("BRENT COUNCIL TAX") == "Brent Council Tax"
    assert cats.tidy("TRANSFER TO SAVINGS") == "Transfer To Savings"
    assert cats.guess("NANDOS SOHO", -2400) == "eating_out"
    assert cats.guess("DISHOOM SHOREDITCH", -5600) == "eating_out"
    assert cats.guess("SAINSBURYS S/MKTS", -1200) == "groceries"


def _osteopath(client):
    a = _account(client)
    start = date(2026, 8, 24)
    _add(a, [{"day": (start + timedelta(days=14 * n)).isoformat(), "amount": -4800, "payee": "Olu Marsh Osteopath",
              "description": "OLU MARSH OSTEOPATH"} for n in range(8)])  # the last one on 30 Nov
    return a


def _events(monkeypatch, days):
    from app import gcal

    monkeypatch.setattr(gcal, "events_between", lambda start, end: [
        {"id": d, "title": "Olu marsh appointment", "all_day": True, "start": d, "end": d} for d in days])


def test_a_place_booked_in_the_calendar_is_expected_only_on_its_appointments(client, monkeypatch):
    from app.modules.finance.backend import plan

    _osteopath(client)
    today = date(2026, 12, 10)
    names = lambda o: [(u["name"], u["day"]) for u in o["upcoming"]]  # noqa: E731
    osteo = lambda o: next(r for r in o["regular"] if r["merchant"].startswith("olu"))  # noqa: E731

    # Without a calendar, the next visit is expected a fortnight on.
    _events(monkeypatch, [])
    assert ("Olu Marsh Osteopath", "2026-12-14") in names(plan.overview(today))
    # Its appointments were in the calendar on the days they were paid, and none is booked: nothing expected.
    _events(monkeypatch, ["2026-11-16", "2026-11-30"])
    o = plan.overview(today)
    assert "Olu Marsh Osteopath" not in {n for n, _ in names(o)}
    assert osteo(o)["next"] is None and osteo(o)["booked"]
    # Booked for another day: expected then.
    _events(monkeypatch, ["2026-11-16", "2026-11-30", "2026-12-17"])
    assert ("Olu Marsh Osteopath", "2026-12-17") in names(plan.overview(today))
    # Booked weeks ahead: no payment soon, and that's the next one.
    _events(monkeypatch, ["2026-11-16", "2026-11-30", "2027-01-20"])
    o = plan.overview(today)
    assert "Olu Marsh Osteopath" not in {n for n, _ in names(o)}
    assert osteo(o)["next"] == "2027-01-20"


def test_an_expected_payment_can_be_skipped_by_hand(client, monkeypatch):
    from app.modules.finance.backend import plan

    _osteopath(client)
    _events(monkeypatch, [])
    today = date(2026, 12, 10)
    u = next(u for u in plan.overview(today)["upcoming"] if u["name"].startswith("Olu"))
    assert client.put("/api/finance/skip", json={"id": u["id"], "day": u["day"]}).status_code == 200
    assert not [x for x in plan.overview(today)["upcoming"] if x["name"].startswith("Olu") and x["day"] == u["day"]]
    client.put("/api/finance/skip", json={"id": u["id"], "day": u["day"], "skip": False})
    assert [x for x in plan.overview(today)["upcoming"] if x["name"].startswith("Olu") and x["day"] == u["day"]]


def test_a_cancellation_email_stops_the_payment_being_expected(client, monkeypatch):
    from app import email_dates, items
    from app.db import transaction
    from app.modules.finance.backend import plan

    _osteopath(client)
    _events(monkeypatch, [])
    today = date(2026, 12, 10)
    with transaction() as c:
        mail = items.create_item(c, kind="document", title="x", source="gmail")
        email_dates.remember(c, mail, "Appointment cancelled", "Your appointment on 14 December 2026 at 2:45pm has been cancelled.",
                             date(2026, 12, 8), "Olu Marsh | Osteopath <bookings@example.com>")
    assert "Olu Marsh Osteopath" not in {u["name"] for u in plan.overview(today)["upcoming"]}


def test_an_emailed_booking_counts_as_an_appointment(client, monkeypatch):
    from app import email_dates, items
    from app.db import transaction
    from app.modules.finance.backend import plan

    _osteopath(client)
    _events(monkeypatch, [])
    today = date(2026, 12, 10)
    with transaction() as c:
        for sent, day in ((date(2026, 11, 20), "30 November 2026"), (date(2026, 12, 9), "21 December 2026")):
            mail = items.create_item(c, kind="document", title="x", source="gmail")
            c.execute("INSERT INTO reminders (id, item_id, due, text, source, created_at) VALUES (?, ?, ?, ?, 'email', ?)",
                      (mail, mail, email_dates.find_dates(day, sent)[0].day.isoformat(),
                       "Appointment with Olu Marsh | Osteopath · 2:45pm", sent.isoformat()))
    assert ("Olu Marsh Osteopath", "2026-12-21") in [(u["name"], u["day"]) for u in plan.overview(today)["upcoming"]]


def test_bank_details_come_from_starling_or_by_hand(client, starling_api):
    client.post("/api/finance/banks/starling/token", json={"token": "good-token-0123456789abcdef"})
    accounts = {a["name"]: a for a in client.get("/api/finance").json()["accounts"]}
    assert (accounts["Personal"]["sort_code"], accounts["Personal"]["account_number"]) == ("608371", "12345678")
    assert accounts["Holiday"]["is_space"] and not accounts["Holiday"]["account_number"]

    mine = client.post("/api/finance/accounts", json={"name": "Joint"}).json()["id"]
    assert client.patch(f"/api/finance/accounts/{mine}", json={"sort_code": "12-34-56", "account_number": "87654321"}).status_code == 200
    joint = next(a for a in client.get("/api/finance").json()["accounts"] if a["id"] == mine)
    assert (joint["sort_code"], joint["account_number"]) == ("123456", "87654321")
    assert client.patch(f"/api/finance/accounts/{mine}", json={"sort_code": "12-34"}).status_code == 422


def test_a_token_without_the_details_scope_is_asked_once(client, starling_api):
    from app.db import connect

    starling_api.append("deny ids")
    client.post("/api/finance/banks/starling/token", json={"token": "good-token-0123456789abcdef"})
    link = client.get("/api/finance").json()["links"][0]
    assert link["no_identifiers"]
    with connect() as c:
        c.execute("UPDATE fin_links SET last_synced_at = NULL")
    asked = sum(u.endswith("/identifiers") for u, _ in [x for x in starling_api if isinstance(x, tuple)])
    client.post(f"/api/finance/links/{link['id']}/sync")
    assert sum(u.endswith("/identifiers") for u, _ in [x for x in starling_api if isinstance(x, tuple)]) == asked


def test_a_fault_at_the_bank_reads_as_words_not_a_status_line(monkeypatch):
    from app.modules.finance.backend.banks import enablebanking, starling

    def down(method, url, **_):
        return httpx.Response(503, text="<html>Service Unavailable</html>", request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", down)
    monkeypatch.setattr(enablebanking, "configured", lambda: True)
    monkeypatch.setattr(enablebanking, "_token", lambda: "t")
    for call in (lambda: enablebanking.banks("gb"), lambda: starling.accounts("token")):
        with pytest.raises(enablebanking.BankError) as e:
            call()
        assert str(e.value) == enablebanking.SERVICE_DOWN and e.value.status == 503


def test_a_running_balance_column_is_not_read_as_money_in(client):
    a = _account(client)
    text = "Date,Description,Amount,Running Balance\n03/12/2026,TESCO,-23.45,976.55\n02/12/2026,SALARY,1000.00,1000.00\n"
    got = client.post(f"/api/finance/accounts/{a}/statement", files={"file": ("s.csv", text.encode())}).json()
    assert sorted(t["amount"] for t in client.get("/api/finance/transactions").json()) == [-2345, 100000]
    # Newest first here, so the first row of the latest day closes it.
    assert got["balance"] == 97655


def test_an_older_statement_leaves_a_newer_balance_alone(client):
    a = _account(client)
    client.patch(f"/api/finance/accounts/{a}", json={"balance": 50000})
    text = "Date,Description,Amount,Balance\n01/01/2020,Old shop,-5.00,10.00\n"
    got = client.post(f"/api/finance/accounts/{a}/statement", files={"file": ("s.csv", text.encode())}).json()
    assert got["balance"] is None and client.get("/api/finance").json()["accounts"][0]["balance"] == 50000


def test_an_ofx_closing_balance_sets_the_balance(client):
    a = _account(client)
    ofx = ("<OFX><BANKTRANLIST><STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261204<TRNAMT>-9.99<FITID>x1<NAME>SPOTIFY</STMTTRN>"
           "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261202<TRNAMT>-5.00<FITID>x2<NAME>PRET</STMTTRN></BANKTRANLIST>"
           "<LEDGERBAL><BALAMT>1234.56<DTASOF>20261205</LEDGERBAL></OFX>")
    got = client.post(f"/api/finance/accounts/{a}/statement", files={"file": ("s.ofx", ofx.encode())}).json()
    assert got["balance"] == 123456 and client.get("/api/finance").json()["accounts"][0]["balance"] == 123456


def test_common_uk_bank_exports_read_right():
    from app.modules.finance.backend import statements

    def read(text):
        return [(r["day"], r["amount"], r["description"]) for r in statements.read("s.csv", text.encode())]

    # HSBC: no heading row.
    assert read("03/12/2026,PRET A MANGER,-4.20\n04/12/2026,ACME SALARY,2500.00\n") == [
        ("2026-12-03", -420, "PRET A MANGER"), ("2026-12-04", 250000, "ACME SALARY")]
    # Starling: the counter party names the shop better than the reference.
    assert read("Date,Counter Party,Reference,Type,Amount (GBP),Balance (GBP)\n03/12/2026,Pret,CARD 1234,CARD,-4.20,995.80\n") == [
        ("2026-12-03", -420, "Pret")]
    # Monzo: both an amount and money out / in columns.
    assert read("Transaction ID,Date,Time,Name,Amount,Description,Money Out,Money In\n"
                "tx_1,03/12/2026,10:00:00,Pret,-4.20,PRET A MANGER,-4.20,\n") == [("2026-12-03", -420, "PRET A MANGER")]
    # A euro account's export, with decimal commas: 12,50 is twelve and a half, not twelve hundred and fifty.
    assert read("Date;Description;Amount\n03.12.2026;Bäckerei;-12,50\n04.12.2026;Salary;1.234,56\n") == [
        ("2026-12-03", -1250, "Bäckerei"), ("2026-12-04", 123456, "Salary")]
    # A UK thousands comma is still a thousands comma.
    assert read("Date,Description,Amount\n03/12/2026,Rent,\"-1,250\"\n") == [("2026-12-03", -125000, "Rent")]


@pytest.fixture
def monzo_api(client, monkeypatch):
    """A pretend Monzo API: one account with a pot, approval in the app still to come, and full history only until
    `api["recent_only"]` is set (Monzo's 5 minutes)."""
    from datetime import UTC, datetime

    today = date.today()
    api = {"approved": False, "recent_only": False, "tokens": {"at-1"}, "refresh": {"rt-1"}, "calls": [], "n": 1}

    def stamp(d, hour="10:00:00"):
        return f"{d.isoformat()}T{hour}.000Z"

    txs = [
        {"id": "tx_old", "created": stamp(today - timedelta(days=200)), "amount": -900, "currency": "GBP",
         "description": "OLD SHOP", "merchant": {"name": "Old Shop"}, "settled": stamp(today - timedelta(days=199)),
         "category": "shopping", "metadata": {}, "notes": ""},
        *[{"id": f"tx_c{i}", "created": stamp(today - timedelta(days=30), f"{9 + i // 60:02d}:{i % 60:02d}:00"), "amount": -100,
           "currency": "GBP", "description": "TFL TRAVEL CH", "merchant": {"name": "TfL"},
           "settled": stamp(today - timedelta(days=29)), "category": "transport", "metadata": {}, "notes": ""}
          for i in range(120)],
        {"id": "tx_tesco", "created": stamp(today), "amount": -1250, "currency": "GBP",
         "description": "TESCO STORES 2041 LONDON GBR", "merchant": {"name": "Tesco"}, "settled": stamp(today),
         "category": "groceries", "metadata": {}, "notes": ""},
        {"id": "tx_pot", "created": stamp(today, "11:00:00"), "amount": -4000, "currency": "GBP",
         "description": "pot_holiday", "merchant": None, "settled": stamp(today), "category": "savings",
         "metadata": {"pot_id": "pot_holiday"}, "notes": ""},
        {"id": "tx_pending", "created": stamp(today, "12:00:00"), "amount": -2599, "currency": "GBP",
         "description": "ZZYZX BISTRO", "merchant": {"name": "Zzyzx Bistro"}, "settled": "",
         "category": "eating_out", "metadata": {}, "notes": ""},
        {"id": "tx_declined", "created": stamp(today, "13:00:00"), "amount": -999, "currency": "GBP",
         "description": "NOPE", "merchant": {"name": "Nope"}, "settled": "", "decline_reason": "INSUFFICIENT_FUNDS",
         "category": "general", "metadata": {}, "notes": ""},
        {"id": "tx_pay", "created": stamp(today, "00:30:00"), "amount": 300000, "currency": "GBP",
         "description": "ACME LTD", "merchant": None, "counterparty": {"name": "ACME LTD"}, "settled": stamp(today),
         "category": "income", "metadata": {}, "notes": "SALARY"},
    ]
    api["txs"] = txs

    def fake(method, url, headers=None, params=None, data=None, timeout=None, **_):
        req = httpx.Request(method, url)
        path = url.removeprefix("https://api.monzo.com")
        api["calls"].append((method, path, params))
        if path == "/oauth2/token":
            if data["client_secret"] != "mnzconf.secret":
                return httpx.Response(401, json={"code": "unauthorized.bad_client"}, request=req)
            if data["grant_type"] == "authorization_code":
                assert data["code"] == "the-code" and data["redirect_uri"] == "https://harbour.example/money/back/monzo"
            else:
                if data["refresh_token"] not in api["refresh"]:
                    return httpx.Response(401, json={"code": "unauthorized.bad_refresh_token"}, request=req)
                api["refresh"].discard(data["refresh_token"])  # each refresh token works once
            api["n"] += 1
            api["tokens"] = {f"at-{api['n']}"}
            api["refresh"].add(f"rt-{api['n']}")
            return httpx.Response(200, json={"access_token": f"at-{api['n']}", "refresh_token": f"rt-{api['n']}",
                                             "expires_in": 21600, "token_type": "Bearer"}, request=req)
        if headers["Authorization"].removeprefix("Bearer ") not in api["tokens"]:
            return httpx.Response(401, json={"code": "unauthorized.bad_access_token"}, request=req)
        if path == "/oauth2/logout":
            return httpx.Response(200, json={}, request=req)
        if not api["approved"]:
            return httpx.Response(403, json={"code": "forbidden.insufficient_permissions"}, request=req)
        if path == "/accounts":
            return httpx.Response(200, json={"accounts": [
                {"id": "acc_1", "type": "uk_retail", "currency": "GBP", "closed": False, "sort_code": "040004",
                 "account_number": "12345678"},
                {"id": "acc_old", "type": "uk_prepaid", "currency": "GBP", "closed": True}]}, request=req)
        if path == "/pots":
            assert params["current_account_id"] == "acc_1"
            return httpx.Response(200, json={"pots": [
                {"id": "pot_holiday", "name": "Holiday", "balance": 54000, "currency": "GBP", "deleted": False},
                {"id": "pot_gone", "name": "Gone", "balance": 0, "currency": "GBP", "deleted": True}]}, request=req)
        if path == "/balance":
            return httpx.Response(200, json={"balance": 123456, "total_balance": 177456, "currency": "GBP"},
                                  request=req)
        if path == "/transactions":
            p = dict(params)
            since = p["since"]
            if since.startswith("tx_"):
                ids = [t["id"] for t in api["txs"]]
                found = api["txs"][ids.index(since) + 1:]
            else:
                start = datetime.fromisoformat(since.replace("Z", "+00:00"))
                if api["recent_only"] and start < datetime.now(UTC) - timedelta(days=90):
                    return httpx.Response(403, json={"code": "forbidden.verification_required"}, request=req)
                found = [t for t in api["txs"] if datetime.fromisoformat(t["created"].replace("Z", "+00:00")) >= start]
            return httpx.Response(200, json={"transactions": found[:int(p["limit"])]}, request=req)
        return httpx.Response(404, json={"code": "not_found"}, request=req)

    monkeypatch.setattr(httpx, "request", fake)
    return api


def _connect_monzo(client):
    start = client.post("/api/finance/banks/monzo/start", json={
        "client_id": "oauth2client_123", "client_secret": "mnzconf.secret",
        "redirect": "https://harbour.example/money/back/monzo"})
    assert start.status_code == 200, start.text
    url = httpx.URL(start.json()["url"])
    assert url.host == "auth.monzo.com" and url.params["client_id"] == "oauth2client_123"
    assert url.params["redirect_uri"] == "https://harbour.example/money/back/monzo"
    return url.params["state"]


def test_connecting_monzo(client, monzo_api):
    assert {"key": "monzo", "name": "Monzo", "connect": "oauth"} in client.get("/api/finance").json()["banks"]
    state = _connect_monzo(client)
    assert client.post("/api/finance/banks/monzo/finish", json={"state": "forged", "code": "x"}).status_code == 400

    # Signed in, but the Monzo app hasn't approved Harbour yet: waiting, not an error.
    got = client.post("/api/finance/banks/monzo/finish", json={"state": state, "code": "the-code"}).json()
    assert got["waiting"] is True and got["added"] == 0
    [link] = client.get("/api/finance").json()["links"]
    assert link["status"] == "waiting" and link["provider"] == "monzo" and link["aspsp"] == "Monzo"
    assert client.post(f"/api/finance/links/{link['id']}/sync").json() == {"added": 0, "waiting": True}

    # Approved in the app: the first sync brings in the whole history at once, across pages.
    monzo_api["approved"] = True
    got = client.post(f"/api/finance/links/{link['id']}/sync").json()
    assert got == {"added": 125, "waiting": False}
    o = client.get("/api/finance").json()
    assert o["links"][0]["status"] == "active"
    assert [(a["name"], a["kind"], a["balance"], a["is_space"]) for a in o["accounts"]] == [
        ("Monzo", "current", 123456, 0), ("Holiday", "savings", 54000, 1)]
    assert (o["accounts"][0]["sort_code"], o["accounts"][0]["account_number"]) == ("040004", "12345678")

    txs = {t["payee"]: t for t in client.get("/api/finance/transactions", params={"limit": 500}).json()}
    assert "Nope" not in txs and "Old Shop" in txs  # declined left out; full history read
    assert txs["Tesco"]["category"] == "groceries" and txs["Tesco"]["description"] == "TESCO STORES 2041 LONDON GBR"
    assert txs["Holiday"]["category"] == "savings"  # into a pot: set aside, not spent
    assert txs["Zzyzx Bistro"]["category"] == "eating_out" and txs["Zzyzx Bistro"]["pending"] == 1
    assert txs["ACME LTD"]["category"] == "income" and txs["ACME LTD"]["description"] == "SALARY"
    assert txs["ACME LTD"]["day"] == date.today().isoformat()

    # Later syncs keep within Monzo's 90 days, and add nothing new.
    monzo_api["recent_only"] = True
    monzo_api["calls"].clear()
    assert client.post(f"/api/finance/links/{link['id']}/sync").json()["added"] == 0
    assert len(client.get("/api/finance/transactions", params={"limit": 500}).json()) == 125
    o = client.get("/api/finance").json()
    assert o["basis"] == "balance" and o["in_hand"] == 123456 and o["reserved"] == 54000

    assert client.delete(f"/api/finance/links/{link['id']}").status_code == 204
    assert any(p == "/oauth2/logout" for _, p, _ in monzo_api["calls"])
    assert client.get("/api/finance").json()["links"] == []


def test_monzo_full_history_after_five_minutes_falls_back_to_90_days(client, monzo_api):
    state = _connect_monzo(client)
    client.post("/api/finance/banks/monzo/finish", json={"state": state, "code": "the-code"})
    monzo_api["approved"] = monzo_api["recent_only"] = True
    [link] = client.get("/api/finance").json()["links"]
    assert client.post(f"/api/finance/links/{link['id']}/sync").json()["added"] == 124  # all but the 200-day-old one


def test_monzo_tokens_are_refreshed_and_kept(client, monzo_api):
    import json as j

    from app.db import connect, transaction

    state = _connect_monzo(client)
    client.post("/api/finance/banks/monzo/finish", json={"state": state, "code": "the-code"})
    monzo_api["approved"] = True
    [link] = client.get("/api/finance").json()["links"]
    client.post(f"/api/finance/links/{link['id']}/sync")
    # The access token runs out: Harbour refreshes once, keeps the new pair, and the old refresh token is spent.
    monzo_api["tokens"] = set()
    assert client.post(f"/api/finance/links/{link['id']}/sync").status_code == 200
    with connect() as c:
        cred = j.loads(c.execute("SELECT session_id FROM fin_links").fetchone()["session_id"])
    assert cred["access_token"] in monzo_api["tokens"] and cred["refresh_token"] in monzo_api["refresh"]
    # An expiring token is refreshed before it's used.
    cred["expires_at"] = 0
    with transaction() as c:
        c.execute("UPDATE fin_links SET session_id = ?", (j.dumps(cred),))
    before = monzo_api["n"]
    client.post(f"/api/finance/links/{link['id']}/sync")
    assert monzo_api["n"] == before + 1
    # Once Monzo won't refresh any more, the connection asks to be connected again.
    monzo_api["tokens"], monzo_api["refresh"] = set(), set()
    client.post(f"/api/finance/links/{link['id']}/sync")
    [link] = client.get("/api/finance").json()["links"]
    assert link["status"] == "expired" and "Connect Monzo again" in link["last_error"]


def test_monzo_needs_a_confidential_client(client, monzo_api):
    bad = client.post("/api/finance/banks/monzo/start", json={
        "client_id": "oauth2client_123", "client_secret": "mnzpub.abc123",
        "redirect": "https://harbour.example/money/back/monzo"})
    assert bad.status_code == 400 and "Confidential" in bad.json()["detail"]
    wrong = client.post("/api/finance/banks/starling/start", json={
        "client_id": "oauth2client_123", "client_secret": "mnzconf.secret",
        "redirect": "https://harbour.example/money/back/monzo"})
    assert wrong.status_code == 422


# ---- The sums in the plan, worked out by hand ----------------------------------------------------------------------

def _bank_account(name, balance, kind="current", uid=None):
    """An account whose balance comes from a bank, unlike one typed in by hand."""
    from app.db import transaction
    from app.modules.finance.backend import ledger

    with transaction() as c:
        c.execute("INSERT OR IGNORE INTO fin_links (id, aspsp, country, created_at) VALUES ('bank', 'Bank', 'GB', '2026-01-01')")
    return ledger.add_account(name, kind, balance=balance, link_id="bank", external_uid=uid or name)


def _monthly(day, amount, description, months=range(6, 12), **more):
    return [{"day": f"2026-{m:02d}-{day:02d}", "amount": amount, "description": description, **more} for m in months]


def test_whats_left_is_the_bank_balance_less_bills_to_come_and_goals(client):
    from app.modules.finance.backend import plan

    today = date(2026, 12, 10)
    client.patch("/api/finance/plan", json={"payday": 25})
    current = _bank_account("Everyday", 100000)
    _bank_account("Rainy day", 50000, kind="savings")
    _account(client, "Typed in long ago", balance=77700)
    _add(current, _monthly(1, -95000, "Rent to landlord", range(7, 13)) + _monthly(20, -3000, "PureGym"))
    client.post("/api/finance/goals", json={"name": "Holiday", "target": 120000, "by_day": "2027-06-01"})

    o = plan.overview(today)
    assert (o["bills_paid"], o["bills_to_come"]) == (95000, 3000)
    # 1,000.00 in hand, less the gym on the 20th and this month's 200.00 for the holiday. The savings and the
    # balance typed in by hand don't count.
    assert (o["in_hand"], o["reserved"], o["left"]) == (100000, 50000, 77000)
    assert (o["days_left"], o["per_day"]) == (15, 77000 // 15)

    # Money already put by goes towards the goal, so it isn't taken off twice.
    _add(current, [{"day": "2026-12-08", "amount": -5000, "description": "To the holiday pot", "hint": "savings", "fixed": True}])
    o = plan.overview(today)
    assert (o["still_to_set_aside"], o["left"]) == (15000, 82000)
    # Putting by more than was needed doesn't make extra to spend.
    _add(current, [{"day": "2026-12-09", "amount": -40000, "description": "To the holiday pot", "hint": "savings", "fixed": True}])
    o = plan.overview(today)
    assert (o["still_to_set_aside"], o["left"]) == (0, 97000)

    client.patch(f"/api/finance/accounts/{current}", json={"balance": 1000})
    o = plan.overview(today)
    assert (o["left"], o["per_day"]) == (-2000, 0)


def test_a_late_bill_still_counts_and_an_early_one_is_paid(client):
    from app.modules.finance.backend import plan

    today = date(2026, 12, 10)
    a = _bank_account("Everyday", 100000)
    _add(a, _monthly(4, -2000, "Octopus Energy") + _monthly(9, -1100, "Netflix") + _monthly(10, -900, "Spotify")
         + _monthly(14, -3000, "PureGym", range(6, 12)) + [{"day": "2026-12-10", "amount": -3000, "description": "PureGym"}])
    o = plan.overview(today)
    # The gym came four days early. The energy bill, nearly a week late, may yet come.
    assert (o["bills_paid"], o["bills_to_come"]) == (3000, 2000 + 1100 + 900)
    # What's ahead shows yesterday's as late, and today's as due rather than late.
    assert [(u["name"], u["late"]) for u in o["upcoming"]] == [("Netflix", True), ("Spotify", False)]


def test_bills_just_after_payday_are_seen_coming_but_not_taken_off_this_month(client):
    from app.modules.finance.backend import plan

    a = _bank_account("Everyday", 100000)
    _add(a, _monthly(2, -95000, "Rent to landlord", range(7, 13)))
    o = plan.overview(date(2026, 12, 20))
    assert [(u["name"], u["day"], u["late"]) for u in o["upcoming"]] == [("Rent Landlord", "2027-01-02", False)]
    assert (o["bills_to_come"], o["left"]) == (0, 100000)


def test_spending_is_compared_with_a_usual_month(client):
    from app.modules.finance.backend import plan

    a = _account(client)
    shop = lambda day, amount, name: {"day": day, "amount": -amount, "description": name, "hint": "groceries",
                                       "fixed": True}  # noqa: E731
    # 80, 100 and 120 in the three months before; August is too long ago to count.
    _add(a, [shop("2026-08-10", 90000, "Harrods food hall"), shop("2026-09-01", 3000, "Tesco"),
             shop("2026-09-30", 5000, "Lidl"), shop("2026-10-14", 10000, "Aldi"), shop("2026-11-19", 12000, "Asda")])
    today = date(2026, 12, 15)
    o = plan.overview(today)
    assert o["categories"] == [{"category": "groceries", "spent": 0, "typical": 10000}]
    # The 15th of 31 days.
    assert (o["usual_by_now"], o["pace"]) == (10000 * 15 // 31, "lower")
    _add(a, [shop("2026-12-01", 3000, "Morrisons"), shop("2026-12-15", 2000, "Ocado")])
    o = plan.overview(today)
    assert (o["spent"], o["pace"]) == (5000, "usual")
    _add(a, [shop("2026-12-14", 1000, "Budgens")])
    assert plan.overview(today)["pace"] == "higher"
    # Money in another currency can't be added to these.
    euros = client.post("/api/finance/accounts", json={"name": "Euros", "currency": "EUR"}).json()["id"]
    _add(euros, [{**shop("2026-12-14", 9900, "Carrefour"), "currency": "EUR"}])
    assert plan.overview(today)["spent"] == 6000


def test_too_little_history_says_nothing_about_the_pace(client):
    from app.modules.finance.backend import plan

    a = _account(client)
    _add(a, [{"day": "2026-12-02", "amount": -9000, "description": "Tesco"}])
    assert plan.overview(date(2026, 12, 15))["pace"] is None


# ---- What counts as a regular payment ------------------------------------------------------------------------------

def _regular(days_and_amounts, today, category="subscriptions"):
    from app.modules.finance.backend import regular

    rows = [{"day": d, "amount": a, "payee": "Somewhere", "description": "", "category": category, "pending": 0}
            for d, a in days_and_amounts]
    return [(r["every"], r["amount"], r["next"]) for r in regular.recurring(today, rows)]


def test_pay_that_falls_either_side_of_the_month_end_is_one_payment_a_month(client):
    days = ["2026-06-30", "2026-07-31", "2026-09-01", "2026-10-01", "2026-10-30", "2026-12-01"]
    [(every, amount, nxt)] = _regular([(d, 250000) for d in days], date(2026, 12, 10), "income")
    assert (every, amount) == ("month", 250000)
    assert "2026-12-30" <= nxt <= "2027-01-01"


def test_a_bill_that_went_up_is_expected_at_its_new_price(client):
    paid = [(f"2026-{m:02d}-09", -4000 if m < 11 else -4600) for m in range(6, 12)]
    assert _regular(paid, date(2026, 11, 20), "bills") == [("month", -4600, "2026-12-09")]
    # A yearly one too.
    assert _regular([("2024-11-20", -30000), ("2025-11-20", -33000)], date(2026, 11, 1), "bills") == [
        ("year", -33000, "2026-11-20")]


def test_a_payment_that_stopped_coming_is_no_longer_expected(client):
    paid = [(f"2026-{m:02d}-05", -1099) for m in range(6, 11)]
    assert _regular(paid, date(2026, 11, 14)) == [("month", -1099, "2026-11-05")]  # nine days late: may still come
    assert _regular(paid, date(2026, 11, 15)) == []


def test_a_weekly_payment_is_regular_only_at_a_steady_price(client):
    def weekly(*amounts):
        return _regular([((date(2026, 11, 2) + timedelta(weeks=n)).isoformat(), -a) for n, a in enumerate(amounts)],
                        date(2026, 12, 1), "eating_out")

    assert weekly(1000, 1000, 1000, 1050) == [("week", -1000, "2026-11-30")]
    assert weekly(1000, 1000, 1000, 1060) == []
    assert weekly(1000, 1000) == []  # twice could be chance


def test_a_payment_on_the_first_or_last_day_of_the_month_counts_in_it():
    from app.modules.finance.backend import regular

    first, last = date(2026, 12, 1), date(2026, 12, 31)
    on = lambda every, nxt: [d.day for d in regular.occurrences({"every": every, "next": nxt}, first, last)]  # noqa: E731
    assert on("month", "2026-12-01") == on("month", "2027-01-01") == [1]
    assert on("month", "2026-12-31") == on("month", "2027-01-31") == [31]
    assert on("week", "2026-12-03") == on("week", "2026-12-31") == [3, 10, 17, 24, 31]
    assert on("year", "2027-12-01") == [1] and on("year", "2027-11-30") == []


# ---- Smaller things kept right -------------------------------------------------------------------------------------

def test_a_goal_asks_for_an_even_share_each_month_left():
    from app.modules.finance.backend import ledger

    ask = lambda **g: ledger.monthly_for({"target": 10000, "saved": 0, "by_day": "2027-03-01", **g}, date(2026, 12, 10))  # noqa: E731
    assert ask() == 3334  # rounded up, so it's reached on time
    assert ask(saved=4000) == 2000
    assert ask(saved=10000) == ask(saved=12000) == ask(by_day=None) == 0
    assert ask(by_day="2026-12-20") == ask(by_day="2026-01-01") == 10000  # due now or overdue: all of it


def test_two_accounts_kept_by_hand_stay_two(client):
    assert _account(client, "Cash") != _account(client, "Cash")
    # A bank's account connected again is the same one, back from hidden.
    a = _bank_account("Everyday", 100, uid="x")
    client.patch(f"/api/finance/accounts/{a}", json={"hidden": True})
    assert _bank_account("Everyday", 100, uid="x") == a
    assert a in {x["id"] for x in client.get("/api/finance").json()["accounts"]}


def test_what_an_unknown_place_might_be(client):
    from app.modules.finance.backend import ledger

    assert ledger._suggestions("Sam Smith & Jo Jones")[0] == "transfer"
    assert ledger._suggestions("Sam and Jo")[0] == "transfer"
    assert ledger._suggestions("Maria Lopez") == ["transfer", "gifts", "home"]
    for place in ("Zzyzx", "Zzyzx Bistro", "The Old Blue Lantern", "zzyzx quux"):
        assert ledger._suggestions(place)[0] == "eating_out", place


def test_a_banks_own_category_helps_only_where_the_words_say_nothing(client):
    a = _account(client)
    _add(a, [{"day": "2026-12-01", "amount": -900, "description": "Zzyzx", "hint": "eating_out"},
             {"day": "2026-12-02", "amount": -901, "description": "Tesco", "hint": "eating_out"},
             # A shop the bank calls income is a refund at most, never pay, when money went out.
             {"day": "2026-12-03", "amount": -902, "description": "Qwerty", "hint": "income"}])
    found = {t["description"]: t["category"] for t in client.get("/api/finance/transactions").json()}
    assert found == {"Zzyzx": "eating_out", "Tesco": "groceries", "Qwerty": "other"}


def _receipt(shop, day, total, **more):
    from app import items, receipts
    from app.db import transaction

    r = receipts.Receipt(shop=shop, day=day, total=total, **more)
    with transaction() as c:
        return items.create_item(c, kind="note", title=receipts.title_for(r), body_html=receipts.to_html(r),
                                 tags=[receipts.TAG])


def _receipts_by_payment(client):
    return {(t["day"], t["description"]): (t["receipt"] or {}).get("id")
            for t in client.get("/api/finance/transactions").json()}


def test_a_payment_finds_its_receipt_only_when_sure(client):
    a = _account(client)
    kettle = _receipt("Harbour Kettles", "2026-12-01", "£1,043.94", lines=[("Kettle", "£1,043.94")],
                      return_by="2026-12-31", warranty_until="2028-12-01")
    late = _receipt("Not On The Pier", "2026-12-01", "£15.00")
    dollars = _receipt("Lamp Works", "2026-12-01", "$20.00")
    _add(a, [
        {"day": "2026-12-04", "amount": -104394, "description": "HARBOURKETTLES.EXAMPLE LEEDS"},
        {"day": "2026-12-02", "amount": -104394, "description": "Somewhere Else"},  # another place
        {"day": "2026-12-02", "amount": -104393, "description": "Harbour Kettles"},  # a penny out
        {"day": "2026-12-08", "amount": -1500, "description": "NOTONTHEPIER"},  # a week later
        {"day": "2026-12-01", "amount": -2000, "description": "Lamp Works"},  # pounds, not dollars
        {"day": "2026-12-02", "amount": 104394, "description": "Harbour Kettles refund"},
    ])
    found = _receipts_by_payment(client)
    assert {k: v for k, v in found.items() if v} == {("2026-12-04", "HARBOURKETTLES.EXAMPLE LEEDS"): kettle}
    got = next(t["receipt"] for t in client.get("/api/finance/transactions").json() if t["receipt"])
    assert (got["return_by"], got["warranty_until"], got["what"]) == ("2026-12-31", "2028-12-01", ["Kettle"])

    # Less sure ones are offered: a week late, or the same place for an amount no exchange rate explains.
    def likely(description):
        t = next(t for t in client.get("/api/finance/transactions").json() if t["description"] == description)
        return [r["id"] for r in client.get(f"/api/finance/transactions/{t['id']}/receipts").json() if r["likely"]]

    assert likely("NOTONTHEPIER") == [late]
    assert likely("Lamp Works") == [dollars]
    assert likely("Somewhere Else") == []


def test_each_receipt_goes_with_the_nearest_payment(client):
    a = _account(client)
    first, second = _receipt("Pier Yoga", "2026-12-01", "£12.00"), _receipt("Pier Yoga", "2026-12-08", "£12")
    _add(a, [{"day": d, "amount": -1200, "description": "PIER YOGA"} for d in ("2026-12-02", "2026-12-08", "2026-12-15")])
    assert _receipts_by_payment(client) == {("2026-12-02", "PIER YOGA"): first, ("2026-12-08", "PIER YOGA"): second,
                                            ("2026-12-15", "PIER YOGA"): None}


def test_a_receipt_chosen_by_hand_is_kept(client):
    from app import items
    from app.db import transaction
    from app.modules.finance.backend import ledger

    a = _account(client)
    right, other = _receipt("Sail Shop", "2026-12-01", "£30.00"), _receipt("Rope Yard", "2026-11-01", "£99.00")
    _add(a, [{"day": "2026-12-01", "amount": -3000, "description": "Sail Shop"},
             {"day": "2026-12-03", "amount": -3000, "description": "SAIL SHOP 2"}])
    ids = {t["description"]: t["id"] for t in client.get("/api/finance/transactions").json()}
    choose = lambda name, r: client.put(f"/api/finance/transactions/{ids[name]}/receipt", json={"receipt_id": r})  # noqa: E731
    receipt = lambda name: {d: r for (_, d), r in _receipts_by_payment(client).items()}[name]  # noqa: E731

    # Taken off one, it goes to the next that fits; chosen for another, it leaves where it was found.
    assert receipt("Sail Shop") == right
    assert choose("Sail Shop", "").status_code == 204
    assert (receipt("Sail Shop"), receipt("SAIL SHOP 2")) == (None, right)
    choose("Sail Shop", None)
    assert receipt("Sail Shop") == right
    choose("Sail Shop", other)
    assert receipt("Sail Shop") == other
    assert choose("Sail Shop", "not-a-receipt").status_code == 404 and receipt("Sail Shop") == other

    # A payment booked under a new id keeps the choice, and one in the trash no longer counts.
    with transaction() as c:
        c.execute("DELETE FROM fin_transactions WHERE id = ?", (ids["Sail Shop"],))
    _add(a, [{"day": "2026-12-02", "amount": -3000, "description": "Sail Shop booked"}])
    ledger.carry_over(a, [{"day": "2026-12-01", "amount": -3000, "category": "shopping", "category_by": "guess",
                           "note": "", "receipt_id": other}])
    assert receipt("Sail Shop booked") == other
    items.trash_item(other)
    assert receipt("Sail Shop booked") != other


def test_a_receipt_shows_its_payment(client):
    from app import modules

    a = _account(client)
    kettle, unpaid = _receipt("Harbour Kettles", "2026-12-01", "£43.94"), _receipt("Lamp Works", "2026-12-01", "£20.00")
    _add(a, [{"day": "2026-12-04", "amount": -4394, "description": "HARBOUR KETTLES"}])
    paid = client.get("/api/finance/transactions").json()[0]
    [shown] = client.get(f"/api/items/{kettle}/receipt/with").json()
    assert shown["day"] == "2026-12-04" and shown["link"].endswith(f"payment={paid['id']}")
    assert client.get(f"/api/finance/transactions/{paid['id']}").json()["receipt"]["id"] == kettle
    assert client.get("/api/finance/transactions/nope").status_code == 404
    assert client.get(f"/api/items/{unpaid}/receipt/with").json() == []
    modules.set_on("finance", False)
    assert client.get(f"/api/items/{kettle}/receipt/with").json() == []


def test_choosing_a_receipt_teaches_a_shops_other_name(client):
    a = _account(client)
    first, second = _receipt("Kim's Pottery", "2026-10-01", "£30.00"), _receipt("Kim's Pottery", "2026-12-01", "£35.00")
    _receipt("Kim's Pottery", "2026-12-01", "£99.00")
    _add(a, [{"day": "2026-10-02", "amount": -3000, "description": "ROE CERAMICS 204"},
             {"day": "2026-12-02", "amount": -3500, "description": "Roe Ceramics 977"},
             {"day": "2026-12-02", "amount": -9900, "description": "ROE GARAGE"}])  # only a word the same
    ids = {t["description"]: t["id"] for t in client.get("/api/finance/transactions").json()}
    choose = lambda r: client.put(f"/api/finance/transactions/{ids['ROE CERAMICS 204']}/receipt", json={"receipt_id": r})  # noqa: E731
    receipts = lambda: [r for _, r in sorted(_receipts_by_payment(client).items())]  # noqa: E731

    assert receipts() == [None, None, None]
    choose(first)
    assert receipts() == [first, None, second]
    # Taken back, it is forgotten.
    choose("")
    assert receipts() == [None, None, None]


def test_shops_are_known_by_their_bank_names():
    from app.place_names import same

    for shop, payee in [("Amazon.co.uk", "AMZNMktplace AB12"), ("Johnlewis", "JOHN LEWIS LEEDS"),
                        ("Café Nero", "CAFE NERO 204"), ("Sainsbury's", "SAINSBURYS S/MKT"), ("EE", "EE LIMITED"),
                        ("myringgo", "RINGO ANYTOWN CC"), ("cancer research", "CANCER RESEARCH UK_3")]:
        assert same(shop, payee), (shop, payee)
    for shop, payee in [("The Lamp Shop", "THE ROPE SHOP"), ("Online Store Ltd", "Another Store Ltd"), ("", "Tesco"),
                        ("Studio 24", "Bar 24"), ("Orders", "Order Online"),
                        ("Bristol Bikes", "HARBOUR BAR BRISTOL"), ("Green Street Coffee", "GREEN COFFEE HOUSE")]:
        assert not same(shop, payee), (shop, payee)


def test_totals_are_read_as_pence():
    from app.receipt_text import pence

    assert pence("£1,042.10") == (104210, "GBP") and pence("GBP 42.10") == (4210, "GBP")
    assert pence("€60") == (6000, "EUR") and pence("42.10") == (4210, "")
    assert pence("-£5.00") == (None, "") and pence("free") == (None, "") and pence("") == (None, "")


def test_a_receipt_in_another_currency_is_matched_by_about_the_amount(client):
    a = _account(client)
    big, small = _receipt("Cloudco", "2026-11-30", "$26.00"), _receipt("Cloudco", "2026-11-30", "$5.00")
    _add(a, [{"day": "2026-12-01", "amount": -1945, "description": "CLOUDCO"},
             {"day": "2026-12-01", "amount": -390, "description": "CLOUDCO INC"},
             {"day": "2026-12-01", "amount": -2600, "description": "CLOUDCO LTD"}])
    found = {d: r for (_, d), r in _receipts_by_payment(client).items()}
    assert found == {"CLOUDCO": big, "CLOUDCO INC": small, "CLOUDCO LTD": None}


def _email(mid, day, subject, sender, address, text):
    from app import items
    from app.db import transaction

    with transaction() as c:
        item_id = items.create_item(c, kind="document", title=subject, source="gmail", source_ref=mid,
                                    created_at=f"{day}T12:00:00+00:00", updated_at=f"{day}T12:00:00+00:00")
        c.execute("UPDATE items SET extracted_text = packtext(?) WHERE id = ?", (text, item_id))
        c.execute("INSERT INTO gmail_messages (id, thread_id, item_id, sender, sent_at, account) VALUES (?, ?, ?, ?, ?, '')",
                  (mid, mid, item_id, sender, f"{day}T12:00:00+00:00"))
        c.execute("INSERT INTO gmail_addresses (message_id, role, address) VALUES (?, 'from', ?)", (mid, address))
    return item_id


def test_a_payment_finds_its_receipt_in_an_email_however_it_is_worded(client):
    from app import receipts as core
    from app.modules.finance.backend import receipts

    a = _account(client)
    booked = _email("m1", "2026-12-01", "Confirmed, Evening Swim", "Quay Baths", "hi@quaybaths.example", "Where Quay Baths\nCost £17.00")
    # The figure without VAT reads as the total; what was paid puts it right.
    net = _email("m2", "2026-12-02", "Lampworks - Proof of payment", "Lampworks", "no-reply@lampworks.example",
                 "Card £69.60\nTotal £58.00 without VAT")
    core.from_email(net)
    # An order charged in two parts is one receipt.
    _email("m3", "2026-12-03", "Ordered: a rope and a bell", "Rope Yard", "orders@ropeyard.example", "Rope 10.00 GBP\nBell 20.00 GBP\nTotal\n30.00 GBP")
    # Sent by whoever took the payment, naming the shop.
    _email("m4", "2026-12-04", "Payment complete", "Tillco", "x@tillco.example", "You paid £8.25 to Corner Harbour Books")
    # Not these: another amount, another shop, cancelled, a week away, a card's bill.
    _email("m5", "2026-12-05", "Your order 1234", "Sail Loft", "x@sailloft.example", "Total £41.00")
    _email("m6", "2026-12-05", "Your news", "Somewhere", "x@somewhere.example", "Sail Loft has jackets for £40.00")
    _email("m7", "2026-12-05", "Order cancelled", "Sail Loft", "x@sailloft.example", "Total £40.00")
    _email("m8", "2026-12-12", "Your order 1235", "Sail Loft", "x@sailloft.example", "Total £40.00")
    _email("m10", "2026-12-05", "Re: jacket", "Sail Loft", "x@sailloft.example", "Please send £40.00")
    _email("m11", "2026-12-05", "Your jackets", "Sail Loft", "x@sailloft.example", "Hire is £40.00 per day")
    _email("m9", "2026-12-06", "Thank you", "Barclaycard", "x@barclaycard.example", "£210.00 received")
    _add(a, [{"day": d, "amount": n, "description": s} for d, n, s in [
        ("2026-12-01", -1700, "SQ *QUAY BATHS LTD"), ("2026-12-02", -6960, "LAMPWORKS LTD 264"),
        ("2026-12-04", -1000, "ROPE YARD"), ("2026-12-05", -2000, "ROPE YARD 2"),
        ("2026-12-04", -825, "CORNER HARBOUR BOOKS"), ("2026-12-05", -4000, "SAIL LOFT"), ("2026-12-06", -21000, "BARCLAYCARD")]])

    assert receipts.find_in_emails() == 5
    rows = {t["description"]: t["receipt"] for t in client.get("/api/finance/transactions").json()}
    assert {k: r and r["total"] for k, r in rows.items()} == {
        "SQ *QUAY BATHS LTD": "£17.00", "LAMPWORKS LTD 264": "£69.60", "ROPE YARD": "£30.00", "ROPE YARD 2": "£30.00",
        "CORNER HARBOUR BOOKS": "£8.25", "SAIL LOFT": None, "BARCLAYCARD": None}
    assert rows["ROPE YARD"]["id"] == rows["ROPE YARD 2"]["id"]
    assert receipts.find_in_emails() == 0

    # Reading the emails again by their own words keeps what the payments taught.
    core.rebuild_from_emails()
    again = {t["description"]: t["receipt"] for t in client.get("/api/finance/transactions").json()}
    assert again == rows

    # One thrown away stays away.
    from app import items
    items.trash_item(rows["SQ *QUAY BATHS LTD"]["id"])
    assert receipts.find_in_emails() == 0 and core.from_email(booked) is None


def test_two_payments_alike_get_an_email_each(client):
    from app.modules.finance.backend import receipts

    a = _account(client)
    for mid in ("p1", "p2"):
        _email(mid, "2026-12-01", "Parking Summary", "noreply@myringgo.example", "noreply@myringgo.example", "Cost: £ 2.30")
    _add(a, [{"day": "2026-12-01", "amount": -230, "description": "RINGO ANYTOWN CC", "external_id": str(n)} for n in range(3)])
    assert receipts.find_in_emails() == 2
    found = [t["receipt"]["id"] for t in client.get("/api/finance/transactions").json() if t["receipt"]]
    assert len(found) == len(set(found)) == 2


def test_undoing_a_category_puts_every_payment_and_the_rule_back(client):
    a = _account(client)
    _add(a, [{"day": "2026-12-01", "amount": -500, "description": "Corner Shop 12"},
             {"day": "2026-12-03", "amount": 700, "description": "CORNER SHOP 99"}])
    before = {t["id"]: (t["category"], t["category_by"]) for t in client.get("/api/finance/transactions").json()}
    assert {c for c, _ in before.values()} == {"other", "income"}
    first = next(i for i, (c, _) in before.items() if c == "other")
    got = client.put(f"/api/finance/transactions/{first}/category", json={"category": "groceries"}).json()
    assert client.post("/api/finance/transactions/category/undo", json=got["was"]).status_code == 204
    assert {t["id"]: (t["category"], t["category_by"]) for t in client.get("/api/finance/transactions").json()} == before
    _add(a, [{"day": "2026-12-05", "amount": -300, "description": "Corner shop"}])
    assert client.get("/api/finance/transactions").json()[0]["category_by"] == "guess"


def test_statements_keep_equal_payments_and_read_names_and_headings_as_written(client):
    from app.modules.finance.backend import statements

    line = "<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261204<TRNAMT>-2.80<NAME>M&amp;S CAFE</STMTTRN>"
    bad = "<STMTTRN><DTPOSTED>20261399<TRNAMT>-1.00<NAME>X</STMTTRN>"
    rows = statements.read("s.ofx", f"<OFX><BANKTRANLIST>{line}{line}{bad}</BANKTRANLIST></OFX>".encode())
    assert [r["description"] for r in rows] == ["M&S CAFE", "M&S CAFE"]
    assert rows[0]["external_id"] != rows[1]["external_id"]
    csv = "Statement date,05/12/2026\n\nDate,Description,Amount\n04/12/2026,Cafe,\u22122.80\n"
    assert [(r["day"], r["amount"]) for r in statements.read("s.csv", csv.encode())] == [("2026-12-04", -280)]
