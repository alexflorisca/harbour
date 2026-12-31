"""A pretend Microsoft: its sign-in, and the parts of Graph that Harbour uses, answering as the real ones do.

It is strict about what the real one is strict about, and about what must never happen: a request without a valid token
or without immutable ids fails, and so does anything that would delete an email.
"""

import base64
import copy
import json
import re
from datetime import UTC, datetime, timedelta
from email import message_from_bytes, policy
from email.utils import getaddresses
from urllib.parse import parse_qsl, quote, unquote, urlsplit

import requests

GRAPH = "https://graph.microsoft.com/v1.0"
WELL_KNOWN = {"inbox": "Inbox", "sentitems": "Sent Items", "deleteditems": "Deleted Items", "junkemail": "Junk Email",
              "drafts": "Drafts", "outbox": "Outbox", "archive": "Archive"}


def answer(status, body=None, headers=None, content=None):
    r = requests.Response()
    r.status_code = status
    r._content = content if content is not None else b"" if body is None else json.dumps(body).encode()
    r.headers.update(headers or {})
    return r


def error(status, code, message="Refused", headers=None):
    return answer(status, {"error": {"code": code, "message": message}}, headers)


class PretendMicrosoft:
    def __init__(self, address="me@outlook.example"):
        self.address = address
        self.folders = {f"F-{k}=": {"id": f"F-{k}=", "displayName": v, "parentFolderId": "root"} for k, v in WELL_KNOWN.items()}
        # A folder every mailbox has that isn't the one it began with.
        self.names: dict[str, str] = {}
        self.messages: dict[str, dict] = {}
        self.files: dict[str, list[dict]] = {}
        self.whole: dict[str, bytes] = {}
        self.log: list[tuple[str, str]] = []
        # What happened in each folder, in order, for its list of changes: (folder, message, there?).
        self.happened: list[tuple[str, str, bool]] = []
        self.sent: list[dict] = []
        self.uploads: dict[str, dict] = {}
        self.refresh = "refresh-1"
        self.access = "access-1"
        self.scope = "https://graph.microsoft.com/Mail.ReadWrite https://graph.microsoft.com/Mail.Send User.Read"
        self.renewals = 0
        self.code_typed = False
        self.fail: list = []
        """Each (method, pattern, what): the next matching request gets `what`, a Response or an exception. A tuple
        ("after", what) does what was asked first."""
        self.made = 0

    # ---------- setting up ----------

    def add(self, mid, subject, sender="Sam Lee <sam@example.com>", folder="inbox", thread=None, days_ago=0.0, read=False,
            flagged=False, body="<p>Hello</p>", headers=None, files=(), to="me@outlook.example", kind=None):
        at = (datetime.now(UTC) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
        thread, mid = f"AAQk'{thread or mid}=", f"AAkALg/{mid}+x="
        self.messages[mid] = {
            "id": mid, "conversationId": thread, "parentFolderId": self.where(folder), "isRead": read, "isDraft": False,
            "flag": {"flagStatus": "flagged" if flagged else "notFlagged"}, "hasAttachments": any(not f.get("isInline") for f in files),
            "receivedDateTime": at, "sentDateTime": at, "subject": subject, "bodyPreview": re.sub("<[^>]+>", "", body)[:255],
            "from": self.person(sender), "toRecipients": [self.person(to)], "ccRecipients": [], "bccRecipients": [], "replyTo": [],
            "internetMessageId": f"<{mid}@mail.example>", "body": {"contentType": "html", "content": body},
            "internetMessageHeaders": [{"name": k, "value": v} for k, v in (headers or {}).items()],
            **({"@odata.type": kind} if kind else {}),
        }
        self.files[mid] = [{"@odata.type": "#microsoft.graph.fileAttachment", "id": f"{mid}-file{n}", "isInline": False,
                            "contentType": "application/pdf", "size": len(f.get("data", b"")), **f} for n, f in enumerate(files)]
        self.happened.append((self.where(folder), mid, True))
        return mid

    @staticmethod
    def person(text):
        name, address = getaddresses([text])[0]
        return {"emailAddress": {"name": name or address, "address": address}}

    def where(self, name):
        return self.names.get(name) or (f"F-{name}=" if name in WELL_KNOWN else name)

    def folder(self, name, parent="root"):
        fid = f"F-{name.lower()}="
        self.folders[fid] = {"id": fid, "displayName": name, "parentFolderId": parent}
        return fid

    def in_folder(self, folder):
        return [m for m in self.messages.values() if m["parentFolderId"] == self.where(folder)]

    def put(self, mid, folder):
        """Move a message, as someone would in Outlook."""
        m = self.messages[mid]
        self.happened += [(m["parentFolderId"], mid, False), (self.where(folder), mid, True)]
        m["parentFolderId"] = self.where(folder)

    def delete(self, mid):
        self.happened.append((self.messages.pop(mid)["parentFolderId"], mid, False))

    # ---------- signing in ----------

    def login(self, url, data):
        assert url.startswith("https://login.microsoftonline.com/common/oauth2/v2.0/")
        if url.endswith("/devicecode"):
            assert "offline_access" in data["scope"]
            return answer(200, {"device_code": "device-1", "user_code": "ABCD-1234", "expires_in": 900, "interval": 0,
                                "verification_uri": "https://microsoft.com/devicelogin"})
        if data["grant_type"].endswith("device_code"):
            assert data["device_code"] == "device-1"
            if not self.code_typed:
                return answer(400, {"error": "authorization_pending"})
        elif data["grant_type"] == "authorization_code":
            assert data["client_secret"] and data["code_verifier"] and data["code"] == "good"
        else:
            # Each sign-in works once, which is stricter than Microsoft says it is.
            if data["refresh_token"] != self.refresh:
                return answer(400, {"error": "invalid_grant", "error_description": "AADSTS70000: secret words"})
            self.renewals += 1
        self.refresh = f"refresh-{self.renewals + 2}"
        self.access = f"access-{self.renewals + 2}"
        return answer(200, {"access_token": self.access, "refresh_token": self.refresh, "expires_in": 3600, "scope": self.scope})

    # ---------- Graph ----------

    def request(self, method, url, params=None, json=None, data=None, headers=None, timeout=None, allow_redirects=True):
        assert url.startswith(GRAPH + "/") and timeout and not allow_redirects
        split = urlsplit(url)
        given = {**dict(parse_qsl(split.query)), **(params or {})}
        path = split.path.removeprefix("/v1.0")
        self.log.append((method, unquote(path)))
        if headers["Authorization"] != f"Bearer {self.access}":
            return error(401, "InvalidAuthenticationToken")
        after = None
        for f in self.fail:
            if f[0] == method and re.search(f[1], unquote(path)):
                self.fail.remove(f)
                if isinstance(f[2], tuple):
                    after = f[2][1]
                    break
                if isinstance(f[2], Exception):
                    raise f[2]
                return f[2]
        assert 'IdType="ImmutableId"' in headers["Prefer"]
        reply = self._answer(method, [unquote(p) for p in path.strip("/").split("/")], given, json, data, headers)
        if isinstance(after, Exception):
            raise after
        return after or reply

    def _answer(self, method, path, params, body, data, headers):
        assert path.pop(0) == "me"
        if path[0] == "mailFolders":
            return self._folder(method, path[1:], params)
        assert path[0] == "messages", path
        if len(path) == 1:
            return self._list(list(self.messages.values()), params) if method == "GET" else self._draft(body, data, headers)
        m = self.messages.get(path[1])
        if not m:
            return error(404, "ErrorItemNotFound", "The specified object was not found in the store.")
        return self._one(method, m, path[2:], params, body)

    def _folder(self, method, path, params):
        assert method == "GET"
        if not path or path[1:] == ["childFolders"]:
            parent = path[0] if path else "root"
            return answer(200, {"value": [self._as_folder(f) for f in self.folders.values() if f["parentFolderId"] == parent]})
        fid = path[0] if path[0] in self.folders else self.where(path[0].lower())
        if fid not in self.folders:
            return error(404, "ErrorItemNotFound", "The specified folder could not be found in the store.")
        if len(path) == 1:
            return answer(200, self._as_folder(self.folders[fid]))
        assert path[1] == "messages"
        if path[2:] == ["delta"]:
            return self._changes(fid, params)
        assert len(path) == 2
        return self._list(self.in_folder(fid), params)

    def _as_folder(self, f):
        return {**f, "childFolderCount": sum(x["parentFolderId"] == f["id"] for x in self.folders.values()),
                "totalItemCount": len(self.in_folder(f["id"]))}

    @staticmethod
    def _shown(m, params):
        shown = copy.deepcopy(m)
        if wanted := params.get("$select"):
            keep = {w.strip() for w in wanted.split(",")} | {"id", "@odata.type"}
            shown = {k: v for k, v in shown.items() if k in keep}
        return shown

    def _changes(self, fid, params):
        assert not set(params) - {"$select", "$orderby", "$deltatoken", "$skiptoken"}
        base = f"{GRAPH}/me/mailFolders/{fid}/messages/delta"
        if "$deltatoken" in params:
            at, wanted = params["$deltatoken"].split("|")
            last = {m: there for f, m, there in self.happened[int(at):] if f == fid}
            value = [self._shown(self.messages[m], {"$select": wanted}) if there else {"id": m, "@removed": {"reason": "deleted"}}
                     for m, there in last.items() if not there or m in self.messages]
            return answer(200, {"value": value, "@odata.deltaLink": f"{base}?$deltatoken={len(self.happened)}|{wanted}"})
        # In two pages, so carrying on is always tried.
        found = sorted(self.in_folder(fid), key=lambda m: m["receivedDateTime"], reverse=True)
        start = int(params.get("$skiptoken", "0").split("|")[0])
        wanted = params.get("$select") or params["$skiptoken"].split("|")[1]
        page = {"value": [self._shown(m, {"$select": wanted}) for m in found[start:start + 2]]}
        page |= ({"@odata.nextLink": f"{base}?$skiptoken={start + 2}|{wanted}"} if found[start + 2:] else
                 {"@odata.deltaLink": f"{base}?$deltatoken={len(self.happened)}|{wanted}"})
        return answer(200, page)

    def _list(self, found, params):
        assert not set(params) - {"$select", "$top", "$filter", "$orderby", "$count", "$search", "$skip"}, params
        assert 1 <= int(params.get("$top", 10)) <= 1000
        if "$search" in params:
            assert "$filter" not in params and "$orderby" not in params
            found = [m for m in found if self._matches(m, params["$search"])]
        if test := params.get("$filter"):
            tests = re.split(r" and (?=[\w/]+ (?:eq|ne|ge|lt) )", test)
            if "$orderby" in params and not tests[0].startswith("receivedDateTime "):
                return error(400, "InefficientFilter", "The restriction or sort order is too complex for this operation.")
            for t in tests:
                key, op, value = t.split(" ", 2)
                value = value[1:-1].replace("''", "'") if value.startswith("'") else {"true": True, "false": False}.get(value, value)
                assert op in ("eq", "ne") or key == "receivedDateTime"

                def said(m, key=key):
                    return m["flag"]["flagStatus"] if key == "flag/flagStatus" else m[key]

                found = [m for m in found if {"eq": said(m) == value, "ne": said(m) != value}.get(op) or
                         (op == "ge" and said(m) >= value) or (op == "lt" and said(m) < value)]
        found = sorted(found, key=lambda m: m["receivedDateTime"], reverse=True)
        top, skip = int(params.get("$top", 10)), int(params.get("$skip", 0))
        page = {"value": [self._shown(m, params) for m in found[skip:skip + top]]}
        if params.get("$count") == "true":
            page["@odata.count"] = len(found)
        if found[skip + top:]:
            following = {**params, "$skip": skip + top}
            page["@odata.nextLink"] = requests.Request("GET", "https://x.example", params=following).prepare().url.replace(
                "https://x.example/", self._came_from())
        return answer(200, page)

    def _came_from(self):
        return GRAPH + quote(self.log[-1][1])

    def _matches(self, m, search):
        assert search[0] == search[-1] == '"'
        for term in search[1:-1].split(" AND "):
            key, _, value = term.rpartition(":") if not term.startswith("\\") else ("", "", term)
            if r := re.fullmatch(r"received(>=|<=)(.+)", term):
                day = m["receivedDateTime"][:10]
                if not (day >= r[2] if r[1] == ">=" else day <= r[2]):
                    return False
                continue
            assert '"' not in value.replace('\\"', ""), "a quote inside a search has to be escaped"
            value = value.replace('\\"', "").lower()
            texts = {"from": json.dumps(m["from"]), "to": json.dumps(m["toRecipients"]), "subject": m["subject"],
                     "hasAttachments": str(m["hasAttachments"]),
                     "": json.dumps([m["from"], m["subject"], m["body"]["content"]])}
            if value not in texts[key].lower():
                return False
        return True

    def _one(self, method, m, path, params, body):
        mid = m["id"]
        if not path:
            if method == "GET":
                return answer(200, self._shown(m, params))
            assert method == "PATCH", "an email is never deleted"
            if not m["isDraft"]:
                assert set(body) <= {"isRead", "flag"}
            m.update(body)
            self.happened.append((m["parentFolderId"], mid, True))
            return answer(200, m)
        if path == ["$value"]:
            return answer(200, content=self.whole[mid])
        if path == ["move"]:
            goal = self.where(body["destinationId"])
            if goal not in self.folders:
                return error(404, "ErrorItemNotFound", "The specified object was not found in the store.")
            self.put(mid, goal)
            return answer(201, self.messages[mid])
        if path == ["createReply"]:
            draft = self._new({"subject": f"RE: {m['subject']}", "conversationId": m["conversationId"],
                               "toRecipients": [m["from"]], "body": {"contentType": "html", "content": "<p>quoted</p>"}})
            self.files[draft["id"]] = [{**f, "id": f"{draft['id']}-old"} for f in self.files[mid] if f.get("isInline")]
            return answer(201, draft)
        if path == ["send"]:
            assert m["isDraft"]
            m["isDraft"] = False
            m["from"] = self.person(self.address)
            self.sent.append({**copy.deepcopy(m), "files": copy.deepcopy(self.files[mid])})
            self.put(mid, "sentitems")
            return answer(202)
        assert path[0] == "attachments"
        if path[1:] == ["createUploadSession"]:
            url = f"https://upload.example/{len(self.uploads)}"
            self.uploads[url] = {"mid": mid, "about": body["AttachmentItem"], "data": b""}
            return answer(201, {"uploadUrl": url})
        if len(path) == 1 and method == "GET":
            return answer(200, {"value": [{k: v for k, v in f.items() if k != "data"} for f in self.files[mid]]})
        if len(path) == 1:
            assert m["isDraft"] and len(body["contentBytes"]) < 4_100_000
            f = {**body, "id": f"{mid}-new{len(self.files[mid])}", "data": base64.b64decode(body.pop("contentBytes"))}
            self.files[mid].append(f)
            m["hasAttachments"] = True
            return answer(201, {"id": f["id"]})
        f = next((f for f in self.files[mid] if f["id"] == path[1]), None)
        if not f:
            return error(404, "ErrorItemNotFound")
        if method == "DELETE":
            assert m["isDraft"], "only a draft's files are taken off"
            self.files[mid].remove(f)
            return answer(204)
        assert path[2:] == ["$value"]
        return answer(200, content=f["data"])

    def _new(self, about):
        self.made += 1
        mid = self.add(f"draft{self.made}", "", folder="drafts", read=True, sender=self.address)
        # As a draft that has no header but what Outlook gives it.
        self.messages[mid].update({"isDraft": True, "toRecipients": [], **about})
        return self.messages[mid]

    def _draft(self, body, data, headers):
        if data is None:
            return answer(201, self._new(body))
        assert headers["Content-Type"] == "text/plain"
        whole = base64.b64decode(data)
        said = message_from_bytes(whole, policy=policy.default)
        draft = self._new({"subject": str(said["Subject"]), "toRecipients": [self.person(str(said["To"]))]})
        self.whole[draft["id"]] = whole
        return answer(201, draft)

    def upload(self, url, data=None, headers=None, timeout=None, allow_redirects=True):
        assert "Authorization" not in headers and not allow_redirects
        up = self.uploads[url]
        start, end, total = map(int, re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", headers["Content-Range"]).groups())
        assert start == len(up["data"]) and end - start + 1 == len(data) <= 4 * 1024 * 1024 and total == up["about"]["size"]
        up["data"] += data
        if len(up["data"]) < total:
            return answer(200, {"nextExpectedRanges": [str(end + 1)]})
        self.files[up["mid"]].append({**up["about"], "id": "uploaded", "data": up["data"]})
        return answer(201)

    def install(self, monkeypatch):
        from app.mailboxes import microsoft

        class Session:
            def request(_, *args, **kwargs):
                return self.request(*args, **kwargs)

        monkeypatch.setattr(microsoft, "_session", Session)
        monkeypatch.setattr(microsoft.requests, "post", lambda url, data, **_: self.login(url, data))
        monkeypatch.setattr(microsoft.requests, "get", lambda url, params, headers, **_: answer(
            200, {"id": f"id-of-{self.address}", "mail": None, "userPrincipalName": self.address, "displayName": "Me"})
            if headers["Authorization"] == f"Bearer {self.access}" else error(401, "no"))
        monkeypatch.setattr(microsoft.requests, "put", self.upload)
        monkeypatch.setattr(microsoft, "WAITS", [0.01] * 6)
        monkeypatch.setattr(microsoft, "_again_after", lambda reply, otherwise: 0.01)
        return self
