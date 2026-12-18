"""Single-step game controls on the user's existing authorized Chrome connection."""
from urllib.parse import urlsplit
import asyncio
import re

ORIGIN = "play2048.co"
MOVES = {"up":"ArrowUp","down":"ArrowDown","left":"ArrowLeft","right":"ArrowRight"}


def supported(url):
    try:
        u=urlsplit(url)
        return (u.scheme=="https" and u.netloc in (ORIGIN,"www."+ORIGIN)
                and u.path in ("","/") and not u.query and not u.fragment)
    except ValueError:
        return False


def tile_grid(rows):
    grid=[[0]*4 for _ in range(4)]
    if not rows:
        raise ValueError("No classic grid visible")
    for attr in rows:
        value=re.search(r"(?:^| )tile-(\d+)(?: |$)",attr)
        pos=re.search(r"tile-position-([1-4])-([1-4])(?: |$)",attr)
        if not value or not pos:
            raise ValueError("Unsupported board")
        x,y=int(pos[1])-1,int(pos[2])-1
        n=int(value[1])
        if n<2 or n & (n-1) or grid[y][x]:
            raise ValueError("Board is moving or invalid")
        grid[y][x]=n
    return tuple(map(tuple,grid))


async def action(engine,move,stop):
    if move not in (*MOVES,"open","read") or stop.is_set():
        return "Stopped before access."
    browser=await engine._get_cdp_browser(allow_launch=False)
    pages=[p for c in browser.contexts for p in c.pages if not p.is_closed() and supported(p.url)]
    if len(pages)>1:
        return "Multiple game tabs. Keep one open."
    if not pages and move=="open" and len(browser.contexts)==1 and not stop.is_set():
        page=await browser.contexts[0].new_page()
        if stop.is_set():
            return "Stopped before navigation."
        await page.goto("https://play2048.co/",timeout=10000,wait_until="domcontentloaded")
    elif pages:
        page=pages[0]
    else:
        return "Open one classic 2048 tab in connected Chrome."
    if not supported(page.url) or stop.is_set():
        return "Target changed or stopped."
    if move=="open":
        await page.bring_to_front()
        return "2048 page opened. Use Read to inspect the board." if supported(page.url) else "Unverified page."
    async def read():
        if stop.is_set() or not supported(page.url):
            raise ValueError
        board=page.locator(".game-container .tile-container")
        if await board.count()!=1 or not await board.is_visible():
            raise ValueError
        return tile_grid(await board.locator(".tile").evaluate_all("els=>els.map(el=>el.className)"))
    before=await read()
    await asyncio.sleep(.15)
    if before!=await read():
        return "Board changed. No input sent."
    if move=="read":
        return "\n".join("   ".join(str(n) if n else "·" for n in row) for row in before)
    if not await page.evaluate("""() => document.visibilityState === 'visible'
          && ['BODY','HTML'].includes(document.activeElement.tagName)
          && !document.querySelector('dialog[open], [aria-modal=true], .game-over, .game-won')"""):
        return "Focus the visible board and dismiss any dialogs first."
    if stop.is_set() or not supported(page.url):
        return "Stopped before the move."
    await page.keyboard.press(MOVES[move])
    await asyncio.sleep(.38)
    return "Grid changed after one move." if await read()!=before else "Move attempted. No verified grid change."


def play(move,stop):
    from actions.browser_automation import browser_automation_engine as engine
    try:
        return engine.run(action(engine,move,stop),timeout=18)
    except Exception:
        return "Unverified. Check connected Chrome and the classic board. No retry."
