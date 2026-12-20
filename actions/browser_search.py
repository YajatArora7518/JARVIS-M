"""Bounded public result fallback in the project's own controlled browser."""
import logging
from urllib.parse import quote_plus, urljoin, urlsplit


class GoogleVerificationRequired(RuntimeError):
    """Google is waiting for its own browser verification or consent."""


async def _search(query, limit, browser="chrome", engine=None):
    from actions.browser_automation import browser_automation_engine as automation
    from actions.web_search import _source_url
    from actions.web_search_providers import _relevant_results
    from actions.browser_automation import is_cdp_active
    from actions.search_preferences import build_search_url
    if browser != "chrome":
        return []  # Never launch a browser or substitute another browser silently.
    url = build_search_url(query, browser=browser, explicit_engine=engine)
    if not is_cdp_active():
        from actions.search_preferences import get_search_preferences
        if get_search_preferences()["global"].get("chrome_google_only") is not True:
            return []
        from actions.browser_automation import ensure_cdp_chrome
        import asyncio
        if not (await asyncio.to_thread(ensure_cdp_chrome, url)).get("success"):
            return []
    host = urlsplit(url).hostname
    provider_host = host
    provider_label = {'www.google.com': 'Google', 'www.bing.com': 'Bing', 'duckduckgo.com': 'DuckDuckGo', 'search.brave.com': 'Brave', 'search.yahoo.com': 'Yahoo', 'www.youtube.com': 'YouTube'}.get(host, host)
    page = await automation.get_or_open_page(host, url, allow_launch=False)
    if page.url != url:
        await page.goto(url, wait_until='domcontentloaded', timeout=20000)
    body = (await page.locator('body').inner_text(timeout=5000))[:10000].casefold()
    if '/sorry/' in page.url or 'unusual traffic' in body or 'not a robot' in body:
        return []  # Login/CAPTCHA/security checks are never bypassed.
    headings = page.locator('a h3, li.b_algo h2 a, a.result__a, a#video-title, .snippet-title a, h3 a')
    await headings.first.wait_for(state='visible', timeout=12000)
    found, seen = [], set()
    for i in range(min(await headings.count(), 8)):
        heading = headings.nth(i)
        title = (await heading.inner_text()).strip()
        tag = await heading.evaluate('(el) => el.tagName.toLowerCase()')
        link = heading if tag == 'a' else heading.locator('xpath=ancestor::a[1]')
        href = await link.get_attribute('href') or ''
        absolute = urljoin(url, href)
        target = _source_url(absolute)
        host = (urlsplit(absolute).hostname or '').lower()
        if not target or host in ('google.com', 'www.google.com'):
            # Google can use opaque /goto links. Follow normally in a temporary
            # tab and use the real final URL; never decode hidden provider state.
            if host not in ('google.com', 'www.google.com') or not href.startswith(('/goto?', '/url?')):
                continue
            temporary = await page.context.new_page()
            try:
                await temporary.goto(absolute, wait_until='domcontentloaded', timeout=12000)
                target = _source_url(temporary.url)
            except Exception:
                target = ''
            finally:
                await temporary.close()
        if not target or target in seen or not title:
            continue
        target_host = (urlsplit(target).hostname or '').lower()
        provider_navigation = target_host == provider_host and not (provider_host == 'www.youtube.com' and urlsplit(target).path == '/watch')
        if target_host in ('google.com', 'www.google.com', 'accounts.google.com') or provider_navigation:
            continue
        seen.add(target)
        found.append({'title':title, 'url':target, 'snippet':'', 'date':'',
                      'source':target_host, 'search_provider':f'Browser {provider_label}'})
        # Irrelevant early cards must not consume the useful-result budget.
        if len(_relevant_results(query, found)) >= limit:
            break
    return _relevant_results(query, found)[:limit]


def _follow_google_result(cdp_url, link, deadline):
    """Follow a visible Google result in a temporary tab using Chrome's navigation."""
    import json
    import time
    import urllib.request
    from urllib.parse import quote
    from actions.web_search import _source_url

    remaining = min(4.0, deadline - time.monotonic())
    if remaining <= 0:
        return ''
    deadline = time.monotonic() + remaining
    tab_id = None
    try:
        request = urllib.request.Request(cdp_url + '/json/new?' + quote(link, safe=''), method='PUT')
        with urllib.request.urlopen(request, timeout=min(remaining, 2.0)) as reply:
            tab_id = json.load(reply)['id']
        while (remaining := deadline - time.monotonic()) > 0:
            with urllib.request.urlopen(cdp_url + '/json/list', timeout=min(remaining, 1.0)) as reply:
                tabs = json.load(reply)
            tab = next((row for row in tabs if row.get('id') == tab_id), None)
            if tab is None:
                return ''
            url = _source_url(tab.get('url', ''))
            host = urlsplit(url).hostname or ''
            if host and host != 'google.com' and not host.endswith('.google.com'):
                return url
            if host == 'consent.google.com' or urlsplit(url).path.startswith('/sorry/'):
                return ''
            time.sleep(0.15)
    except (OSError, KeyError, ValueError) as error:
        logging.getLogger(__name__).debug('Google result navigation failed (%s)', type(error).__name__)
    finally:
        if tab_id:
            try:
                with urllib.request.urlopen(cdp_url + '/json/close/' + quote(tab_id, safe=''), timeout=1.0):
                    pass
            except OSError:
                pass
    return ''


def _google_chrome_results(query, limit):
    """Open a Google search tab in controlled Chrome and read visible organic links."""
    import json
    import time
    import urllib.request
    import websocket
    from urllib.parse import quote
    from actions.browser_automation import CDP_URL, ensure_cdp_chrome, is_cdp_active
    from actions.web_search import _source_url

    url = "https://www.google.com/search?q=" + quote_plus(query)
    if not is_cdp_active() and not ensure_cdp_chrome("about:blank").get("success"):
        return []
    request = urllib.request.Request(CDP_URL + "/json/new?" + quote(url, safe=""), method="PUT")
    with urllib.request.urlopen(request, timeout=5) as response:
        tab = json.load(response)
    socket = websocket.create_connection(tab["webSocketDebuggerUrl"], timeout=4, suppress_origin=True)
    expression = """(() => {
        if (location.pathname.startsWith('/sorry/') || location.hostname === 'consent.google.com') return {blocked: true};
        if (location.hostname !== 'www.google.com' || location.pathname !== '/search') return [];
        return Array.from(document.querySelectorAll('a h3')).filter(h => h.getClientRects().length)
            .map(h => [h.innerText, h.closest('a').href]);
    })()"""
    try:
        deadline = time.monotonic() + 15
        sequence = 0
        while time.monotonic() < deadline:
            sequence += 1
            socket.send(json.dumps({"id":sequence,"method":"Runtime.evaluate","params":{
                "expression":expression,"returnByValue":True}}))
            message = json.loads(socket.recv())
            if message.get("id") != sequence:
                continue
            rows = message.get("result", {}).get("result", {}).get("value", [])
            if isinstance(rows, dict) and rows.get("blocked"):
                logging.getLogger(__name__).info("Google requires browser verification or consent")
                raise GoogleVerificationRequired()
            if not isinstance(rows, list):
                continue
            results = {}
            for title, link in rows[:10]:
                if not title.strip():
                    continue
                target = _source_url(link)
                location = urlsplit(target)
                if (location.scheme == 'https' and location.netloc in ('google.com', 'www.google.com')
                        and location.path in ('/goto', '/url') and location.query):
                    target = _follow_google_result(CDP_URL, target, deadline)
                host = urlsplit(target).hostname
                if host and host != "google.com" and not host.endswith(".google.com"):
                    results[target] = {"title":title,"url":target,"source":host,"snippet":"",
                                       "date":None,"search_provider":"Browser Google"}
                if len(results) >= limit:
                    break
            if rows:
                return list(results.values())
            time.sleep(.3)
        return []
    finally:
        socket.close()


def search_in_browser(query, limit=3, browser="chrome", engine=None, *, report_verification=False):
    from actions.browser_automation import browser_automation_engine as automation
    try:
        from actions.search_preferences import get_search_preferences
        if browser == "chrome" and engine == "google" and get_search_preferences()["global"].get("chrome_google_only") is True:
            return _google_chrome_results(str(query), max(1, min(10, int(limit))))
        return automation.run(_search(str(query), max(1, min(3, int(limit))), browser, engine), timeout=55)
    except GoogleVerificationRequired:
        if report_verification:
            raise
        return []
    except Exception as exc:
        logging.getLogger(__name__).warning('Browser search unavailable (%s)', type(exc).__name__)
        return []  # Source-based answering will explicitly report unavailable evidence.


# Search in an RC never attaches to a pre-existing debugging port or signed-in Chrome.
import threading as _threading
import time as _time
_search_guard = _threading.Lock()
_search_history = {}


def _blank_google(query,root,headless):
    """Use one installed Chrome process. No debugging endpoint or provider retry."""
    import os
    from pathlib import Path
    import subprocess
    from uuid import uuid4
    from bs4 import BeautifulSoup
    exe = next((p for k in ("ProgramFiles","ProgramFiles(x86)") if os.getenv(k)
                and (p:=Path(os.environ[k])/"Google"/"Chrome"/"Application"/"chrome.exe").is_file()),None)
    if exe is None:
        return False,"Chrome is missing from the standard installation folders.","FAILED"
    profile = root/"blank-chrome"/str(uuid4())
    profile.mkdir(parents=True)
    if profile.resolve()!=profile:
        raise PermissionError("Untrusted browser profile")
    url = "https://www.google.com/search?q="+quote_plus(query)
    from core import smoke_isolation as iso
    proc = subprocess.run([str(exe),"--user-data-dir="+str(profile),"--no-first-run",
            "--no-default-browser-check","--disable-sync","--disable-extensions",
            "--disable-background-networking","--headless=new","--disable-gpu","--dump-dom",url],
            capture_output=True,timeout=20,env=iso.external_app_env(),creationflags=subprocess.CREATE_NO_WINDOW)
    if proc.returncode:
        return False,f"Chrome exited with code {proc.returncode}.","FAILED"
    doc = BeautifulSoup(proc.stdout,"html.parser")
    if (doc.select_one("#captcha-form, .g-recaptcha, form[action*='consent.google'], iframe[src*='recaptcha']")
            or any(s in doc.get_text(" ",strip=True).lower() for s in ("unusual traffic","before you continue to google"))):
        return False,"Google requires verification or consent. Use another provider?", "BLOCKED"
    for heading in doc.select("a[href] h3"):
        host = urlsplit(heading.find_parent("a")["href"]).hostname or ""
        title = heading.get_text(" ",strip=True)
        if host and title and host!="google.com" and not host.endswith(".google.com"):
            return True,title[:130]+" — "+host,"COMPLETED"
    return False,"No external organic result could be verified. Try another provider?","UNKNOWN"


def disposable_search(query,*,headless=False):
    from core import smoke_isolation as iso
    if not iso.active():
        raise PermissionError("Disposable profile required")
    key = (iso._root," ".join(query.casefold().split()))
    with _search_guard:
        record = _search_history.get(key)
        if record and record[0] is None:
            return dict(success=False,verified=False,status="UNKNOWN",message="Unknown — the original search is active. Wait for its result.")
        if record and _time.monotonic()-record[0]<10:
            return record[1].copy()
        _search_history[key] = (None,None)
    try:
        ok,detail,status = _blank_google(query,iso._root,headless)
    except Exception as exc:
        ok = False
        status = "UNKNOWN"
        detail = ("Search timed out" if type(exc).__name__ in ("TimeoutError","TimeoutExpired") else
                  "Chrome session unavailable ("+type(exc).__name__+")")+". Check Chrome before trying again. Use another provider?"
    prefix = "Verified success" if ok else "Unknown" if status=="UNKNOWN" else "Verified failure"
    result = dict(success=ok,verified=ok,status=status,message=prefix+" — "+detail)
    with _search_guard:
        _search_history[key] = (_time.monotonic(),result)
    return result.copy()
