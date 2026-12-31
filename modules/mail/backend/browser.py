"""Pressing the buttons on an unsubscribe page in a real browser, for pages that only work with their scripts.

Uses the Chrome (or Chromium, Edge or Brave) already on the computer Harbour runs on, without a window and with an
empty profile that is deleted afterwards, so it never sees your tabs, sign-ins or history. It is driven over
Chrome's own DevTools connection. Without a browser, those pages are left for you to open.
"""

import json
import logging
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

from app.public import resolve

from . import gate
from . import unsubscribe_page as pages

log = logging.getLogger(__name__)

MAC_APPS = ["Google Chrome.app/Contents/MacOS/Google Chrome", "Chromium.app/Contents/MacOS/Chromium",
            "Microsoft Edge.app/Contents/MacOS/Microsoft Edge", "Brave Browser.app/Contents/MacOS/Brave Browser"]
# Edge comes with Windows.
WINDOWS_APPS = ["Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe",
                "BraveSoftware/Brave-Browser/Application/brave.exe"]
COMMANDS = ["google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"]
FLAGS = ["--headless=new", "--remote-debugging-port=0", "--no-first-run", "--no-default-browser-check",
         "--disable-extensions", "--disable-sync", "--disable-background-networking", "--disable-component-update",
         "--mute-audio", "--use-mock-keychain", "--password-store=basic", "--block-new-web-contents",
         # Everything goes through `gate`: this computer's own addresses too, and nothing around it.
         "--proxy-bypass-list=<-loopback>", "--disable-quic", "--webrtc-ip-handling-policy=disable_non_proxied_udp",
         "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
         # Keeps a page's frames in one process, so every request they make passes the check below.
         "--disable-site-isolation-trials", "--disable-features=IsolateOrigins,site-per-process"]
MAX_STEPS = 5
# Some pages redraw themselves at every tick, so what's left to do is looked at afresh this many times at most.
MAX_LOOKS = 20
TIME_LIMIT = 60
SKIP = {"Image", "Media", "Font"}
# One at a time: a burst of unsubscribes shouldn't open a browser each.
_one = threading.Lock()

# Copies the page with each control numbered, its live state written into its attributes, and what can't be seen marked.
SNAPSHOT = """(() => {
  const all = [...document.documentElement.querySelectorAll('*')];
  const copy = document.documentElement.cloneNode(true);
  const twins = [...copy.querySelectorAll('*')];
  all.forEach((el, i) => {
    const twin = twins[i];
    const seen = el.checkVisibility ? el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true }) : true;
    if (!seen) twin.setAttribute('%(hidden)s', '');
    if (el.matches('input,select,textarea,button,a,[role=button],[role=switch],[role=checkbox]')) {
      el.setAttribute('%(ref)s', i);
      twin.setAttribute('%(ref)s', i);
      if (el.matches('input[type=checkbox],input[type=radio]')) twin.toggleAttribute('checked', el.checked);
      else if (el.matches('input')) twin.setAttribute('value', el.value);
      if (el.matches('textarea')) twin.textContent = el.value;
      if (el.matches('select')) [...twin.options].forEach((o, n) => o.toggleAttribute('selected', n === el.selectedIndex));
      twin.toggleAttribute('disabled', !!el.disabled);
    }
  });
  return copy.outerHTML;
})()""" % {"ref": pages.REF, "hidden": pages.HIDDEN}

ACT = """(async (steps) => {
  const at = (ref) => document.querySelector('[%(ref)s="' + ref + '"]');
  const pause = () => new Promise((r) => setTimeout(r, 80));
  const changed = (el) => ['input', 'change', 'blur'].forEach((t) => el.dispatchEvent(new Event(t, { bubbles: true })));
  const put = (el, v) => {
    const own = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value');
    own.set.call(el, v);
    changed(el);
  };
  window.open = (u) => { if (u) location.href = u; return null; };
  document.querySelectorAll('[target]').forEach((el) => el.removeAttribute('target'));
  for (const [ref, value] of steps.values) {
    const el = at(ref);
    if (!el) return false;
    put(el, value);
    await pause();
  }
  for (const [ref, on] of steps.ticks) {
    const el = at(ref);
    if (!el) return false;
    const is = 'checked' in el ? el.checked : el.getAttribute('aria-checked') === 'true' || el.getAttribute('aria-pressed') === 'true';
    if (is !== on) { el.click(); await pause(); }
  }
  const press = steps.press && at(steps.press);
  if (steps.press && !press) return false;
  // Left to run after this has answered, since the page may go elsewhere.
  if (press) setTimeout(() => { press.disabled = false; press.click(); }, 20);
  else if (steps.form) setTimeout(() => at(steps.form)?.form?.requestSubmit(), 20);
  return true;
})""" % {"ref": pages.REF}


class Trouble(Exception):
    """The browser couldn't be started or stopped answering."""


def find() -> str | None:
    """The browser to use, or None. HARBOUR_BROWSER names one, or turns this off with "off"."""
    chosen = os.environ.get("HARBOUR_BROWSER", "").strip()
    if chosen:
        return None if chosen.lower() == "off" else shutil.which(chosen)
    if sys.platform == "win32":
        folders = [Path(p) for p in map(os.environ.get, ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")) if p]
        for app in WINDOWS_APPS:
            for folder in folders:
                if (folder / app).is_file():
                    return str(folder / app)
    for folder in (Path("/Applications"), Path.home() / "Applications"):
        for app in MAC_APPS:
            if (folder / app).is_file():
                return str(folder / app)
    return next((p for p in map(shutil.which, COMMANDS) if p), None)


class _Page:
    """One tab, driven over the DevTools connection."""

    def __init__(self, ws, check: Callable[[str], None], deadline: float):
        self.ws, self.check, self.deadline = ws, check, deadline
        self.last = 0
        self.session = None
        self.checked: dict[str, bool] = {}
        self.loading = 0.0

    def _allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        if parts.scheme in ("data", "blob", "about"):
            return True
        host = f"{parts.scheme}://{parts.netloc}"
        if host not in self.checked:
            try:
                self.check(url)
                self.checked[host] = True
            except Exception:
                self.checked[host] = False
        return self.checked[host]

    def send(self, method: str, params: dict | None = None) -> int:
        self.last += 1
        message = {"id": self.last, "method": method, "params": params or {}}
        if self.session:
            message["sessionId"] = self.session
        self.ws.send(json.dumps(message))
        return self.last

    def _event(self, m: dict) -> None:
        method, params = m.get("method"), m.get("params") or {}
        if method == "Fetch.requestPaused":
            ok = params.get("resourceType") not in SKIP and self._allowed(params["request"]["url"])
            if ok:
                self.loading = time.monotonic()
                self.send("Fetch.continueRequest", {"requestId": params["requestId"]})
            else:
                self.send("Fetch.failRequest", {"requestId": params["requestId"], "errorReason": "BlockedByClient"})
        elif method == "Page.javascriptDialogOpening":
            # "Are you sure you want to unsubscribe?"
            self.send("Page.handleJavaScriptDialog", {"accept": True})

    def _next(self, wait: float) -> dict | None:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise Trouble("the page took too long")
        try:
            return json.loads(self.ws.recv(timeout=min(wait, left)))
        except TimeoutError:
            return None

    def call(self, method: str, params: dict | None = None) -> dict:
        wanted = self.send(method, params)
        while True:
            m = self._next(20)
            if m is None:
                raise Trouble("the browser stopped answering")
            if m.get("id") == wanted:
                if "error" in m:
                    raise Trouble(m["error"].get("message", "the browser refused"))
                return m.get("result") or {}
            self._event(m)

    def pump(self, seconds: float) -> None:
        until = time.monotonic() + seconds
        while (left := until - time.monotonic()) > 0:
            m = self._next(left)
            if m:
                self._event(m)

    def run(self, script: str, wait: bool = False):
        out = self.call("Runtime.evaluate", {"expression": script, "returnByValue": True, "awaitPromise": wait})
        return (out.get("result") or {}).get("value")

    def settle(self, limit: float = 12) -> str:
        """The page once it has stopped loading and changing."""
        self.pump(0.8)
        until, before, same = time.monotonic() + limit, None, 0
        while time.monotonic() < until:
            try:
                now = self.run("document.readyState + '|' + location.href + '|' + (document.body ? document.body.innerText.length : 0)")
            except Trouble:
                now = None  # between two pages
            quiet = time.monotonic() - self.loading > 0.8
            same = same + 1 if now and now == before and now.startswith("complete") and quiet else 0
            if same >= 2:
                break
            before = now
            self.pump(0.4)
        return self.run(SNAPSHOT) or ""


def _start(path: str, profile: str, proxy: str) -> tuple[subprocess.Popen, str]:
    flags = list(FLAGS)
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        flags.append("--no-sandbox")  # Chrome won't start as root (a container) with it
    process = subprocess.Popen([path, *flags, f"--proxy-server=http://{proxy}", f"--user-data-dir={profile}", "about:blank"],
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    port_file = Path(profile) / "DevToolsActivePort"
    for _ in range(150):
        if process.poll() is not None:
            break
        lines = port_file.read_text().split("\n") if port_file.exists() else []
        if len(lines) >= 2 and lines[1]:
            return process, f"ws://127.0.0.1:{lines[0]}{lines[1]}"
        time.sleep(0.1)
    process.kill()
    process.wait()
    raise Trouble("the browser didn't start")


def leave(url: str, email: str, check: Callable[[str], None],
          reach: Callable[[str, int], str] = resolve) -> bool:
    """Open an unsubscribe page and do what it asks. True once the page says it's done. `check` raises for an
    address the page isn't allowed to open, and `reach` for a server it isn't allowed to connect to (see `gate`)."""
    path = find()
    if not path:
        return False
    from websockets.sync.client import connect

    check(url)
    with (_one, gate.opened(reach) as proxy,
          tempfile.TemporaryDirectory(prefix="harbour-browser-", ignore_cleanup_errors=True) as profile):
        process, address = _start(path, profile, proxy)
        try:
            with connect(address, max_size=None, proxy=None) as ws:
                page = _Page(ws, check, time.monotonic() + TIME_LIMIT)
                target = page.call("Target.createTarget", {"url": "about:blank"})["targetId"]
                page.session = page.call("Target.attachToTarget", {"targetId": target, "flatten": True})["sessionId"]
                page.call("Page.enable")
                page.call("Network.enable")
                page.call("Network.setBypassServiceWorker", {"bypass": True})
                page.call("Fetch.enable", {"patterns": [{"urlPattern": "*"}]})
                page.call("Page.navigate", {"url": url})
                return _work(page, email)
        except (OSError, Trouble) as e:
            raise Trouble(str(e)) from e
        except Exception as e:
            if type(e).__module__.startswith("websockets"):
                raise Trouble("the browser stopped") from e
            raise
        finally:
            process.terminate()
            try:
                process.wait(5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


def _work(page: _Page, email: str) -> bool:
    done: set[tuple] = set()
    visited: set[str] = set()
    pressed = 0
    begun = False
    for _ in range(MAX_LOOKS):
        soup = pages.parse(page.settle())
        here = page.run("location.href") or ""
        visited.add(here)
        if pages.says_done(soup, sent=pressed > 0):
            return True
        plan = pages.plan(soup, here, email, visited, begun)
        if pressed == MAX_STEPS or not plan or plan.key() in done:
            return False
        done.add(plan.key())

        def ref(el) -> str | None:
            return el.get(pages.REF) if el is not None else None

        inside = plan.form.find(attrs={pages.REF: True}) if plan.form is not None else None
        steps = {"values": [[ref(el), v] for el, v in [*plan.fill, *plan.choose]],
                 "ticks": [[ref(el), on] for el, on in plan.tick], "press": ref(plan.press), "form": ref(inside)}
        # False when the page redrew itself part way, so the rest is found again.
        if page.run(f"{ACT}({json.dumps(steps)})", wait=True):
            pressed += 1
            begun = False
        else:
            begun = True
    return False
