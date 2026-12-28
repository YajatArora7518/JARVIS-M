"""Best-effort visual feedback. Worker threads never call QWidget methods."""
import asyncio
import time
import weakref

_overlay = None
_CLICK_LEAD_IN_SEC = 0.10


def bind(widget):
    global _overlay
    _overlay = weakref.ref(widget)


def point(x=None, y=None, *, click=True):
    widget = _overlay() if _overlay else None
    if widget is None:
        return
    try:
        if x is None or y is None:
            import win32gui
            x, y = win32gui.GetCursorPos()
        widget.action_point.emit(float(x), float(y), click)
        if click:
            # Brief bounded lead-in so the Qt overlay paints the hammer at target before physical click.
            time.sleep(_CLICK_LEAD_IN_SEC)
    except Exception:
        # Shutting down the UI must not cause a tool to repeat a click.
        pass


def control(element):
    if not _overlay or _overlay() is None:
        return
    try:
        rect = element.rectangle() if hasattr(element, 'rectangle') else element.CurrentBoundingRectangle
        if rect.right > rect.left and rect.bottom > rect.top:
            point((rect.left + rect.right)/2, (rect.top + rect.bottom)/2)
    except Exception:
        pass


async def web(element, selector=None):
    if not _overlay or _overlay() is None:
        return
    try:
        if selector is not None:
            element = element.locator(selector).first
        # Only highlight a visible, foreground element. Never read page content.
        xy = await asyncio.wait_for(element.evaluate("""el => {
            if (window !== top || !document.hasFocus() || document.hidden) return null;
            const r = el.getBoundingClientRect(), x=r.left+r.width/2, y=r.top+r.height/2;
            if (!r.width || !r.height || !el.contains(document.elementFromPoint(x,y))) return null;
            const edge = Math.max(0,(outerWidth-innerWidth)/2);
            return [(screenX+edge+x)*devicePixelRatio,
                    (screenY+outerHeight-innerHeight-edge+y)*devicePixelRatio];
        }"""), timeout=0.12)
        if isinstance(xy, list) and len(xy) == 2:
            point(*xy)
    except Exception:
        pass


def window(hwnd):
    """Keyboard/window commands have no pointer. Indicate the affected title bar."""
    if not _overlay or _overlay() is None:
        return
    try:
        import win32gui
        left, top, right, bottom = win32gui.GetWindowRect(hwnd)
        if not win32gui.IsIconic(hwnd) and right > left and bottom > top:
            point((left + right)/2, min(top + 24, bottom-1), click=False)
    except Exception:
        pass
