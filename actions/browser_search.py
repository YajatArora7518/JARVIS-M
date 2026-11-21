"""Bounded public result fallback in the project's own controlled browser."""
import logging
from urllib.parse import quote_plus, urljoin, urlsplit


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
            results = {}
            for title, link in rows:
                target = _source_url(link)
                host = urlsplit(target).hostname if target else None
                if host and host != "google.com" and not host.endswith(".google.com") and title.strip():
                    results[target] = {"title":title,"url":target,"source":host,"snippet":"",
                                       "date":None,"search_provider":"Browser Google"}
            if results:
                return list(results.values())[:limit]
            time.sleep(.3)
        return []
    finally:
        socket.close()


def search_in_browser(query, limit=3, browser="chrome", engine=None):
    from actions.browser_automation import browser_automation_engine as automation
    try:
        from actions.search_preferences import get_search_preferences
        if browser == "chrome" and engine == "google" and get_search_preferences()["global"].get("chrome_google_only") is True:
            return _google_chrome_results(str(query), max(1, min(10, int(limit))))
        return automation.run(_search(str(query), max(1, min(3, int(limit))), browser, engine), timeout=55)
    except Exception as exc:
        logging.getLogger(__name__).warning('Browser search unavailable (%s)', type(exc).__name__)
        return []  # Source-based answering will explicitly report unavailable evidence.
