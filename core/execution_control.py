"""Bounded waiting with explicit cooperative cancellation; never kills a thread."""
import contextvars
import threading
import time
import math

_slots = threading.BoundedSemaphore(8)
_current = contextvars.ContextVar('jarvis_execution', default=None)


class ExecutionStopped(Exception):
    def __init__(self, status, may_continue=False):
        self.status = status
        self.may_continue = may_continue
        super().__init__(status)


from contextlib import contextmanager

_desktop_control = contextvars.ContextVar("desktop_control", default=None)


@contextmanager
def command_scope(control):
    scope = _desktop_control.set(control)
    token = _current.set((float("inf"), control.cancelled))
    try:
        control.check()
        yield
    finally:
        _current.reset(token)
        _desktop_control.reset(scope)


def command_checkpoint():
    control = _desktop_control.get()
    if control:
        control.check()


def execution_cancelled():
    """Handlers may check this between external operations."""
    current = _current.get()
    return bool(current and (current[1].is_set() or time.monotonic() >= current[0]))


def bounded_call(function, timeout, cancel_event=None):
    command_checkpoint()
    timeout = float(timeout)
    if not math.isfinite(timeout):
        raise ValueError('Execution timeout must be finite')
    if timeout <= 0:
        raise ExecutionStopped('TIMED_OUT')
    deadline = time.monotonic() + timeout
    parent = _current.get()
    if parent:
        deadline = min(deadline, parent[0])
    cancelled = cancel_event or (parent[1] if parent else threading.Event())
    if cancelled.is_set():
        raise ExecutionStopped('CANCELLED')
    if not _slots.acquire(blocking=False):
        raise ExecutionStopped('BLOCKED')
    done = threading.Event()
    result = []
    context = contextvars.copy_context()

    def run():
        token = _current.set((deadline, cancelled))
        co_init = False
        try:
            import pythoncom
            pythoncom.CoInitialize()
            co_init = True
        except Exception:
            pass
        try:
            if execution_cancelled():
                raise ExecutionStopped('CANCELLED')
            result.append((True, function()))
        except BaseException as exc:
            result.append((False, exc))
        finally:
            if co_init:
                try:
                    import pythoncom
                    pythoncom.CoUninitialize()
                except Exception:
                    pass
            _current.reset(token)
            _slots.release()
            done.set()

    worker = threading.Thread(target=lambda: context.run(run), name='jarvis-tool', daemon=True)
    try:
        worker.start()
    except BaseException:
        _slots.release()
        raise
    while not done.wait(min(.02, max(0, deadline - time.monotonic()))):
        if cancelled.is_set():
            raise ExecutionStopped('CANCELLED', True)
        if time.monotonic() >= deadline:
            cancelled.set()
            worker.join(timeout=.10)
            raise ExecutionStopped('TIMED_OUT', worker.is_alive())
    if cancelled.is_set():
        raise ExecutionStopped('CANCELLED')
    if time.monotonic() >= deadline:
        raise ExecutionStopped('TIMED_OUT')
    worker.join(timeout=.05)
    ok, value = result[0]
    if not ok:
        raise value
    return value


def result_status(result):
    """Completion status is stricter than legacy invocation success."""
    get = result.get if isinstance(result, dict) else lambda key, default=None: getattr(result, key, default)
    status = str(get('status', '') or '').upper()
    if status in {'FAILED', 'CANCELLED', 'TIMED_OUT', 'BLOCKED', 'UNKNOWN', 'PARTIALLY_COMPLETED'}:
        return status
    if get('success') is False:
        return 'FAILED'
    verification = get('verification', {})
    if get('verified') is False or isinstance(verification, dict) and verification.get('verified') is False:
        return 'UNKNOWN'
    return 'SUCCESS' if get('success') is True else 'UNKNOWN'
