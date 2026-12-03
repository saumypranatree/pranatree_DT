"""Twin clock: one time source for the extension's animations, simulations and refresh timers (pure Python).

Normally `now()` is time.monotonic() (plus an offset that is 0 until `set` / `advance` / `release` move it), so
behaviour is identical to calling time.monotonic() directly. The video capture extension freezes the clock and
steps it frame by frame (T0 + f / fps), which makes renders independent of how long each frame takes to render.

    freeze(t=None)  stop the clock (at `t`, default: the current time)
    set(t)          jump to `t` (frozen: new frozen value; running: continue from `t`)
    advance(dt)     move forward by `dt` seconds (frozen or running)
    release()       run again, continuing from the frozen value (no jump)
    is_frozen()

Leave time.perf_counter() (profiling) alone; it measures real elapsed time on purpose.
"""

import time

_offset = 0.0     # added to time.monotonic() while running
_frozen = None    # frozen value, or None while running


def now():
    """Current twin time in seconds (monotonic clock unless frozen)."""
    if _frozen is not None:
        return _frozen
    return time.monotonic() + _offset


def is_frozen():
    return _frozen is not None


def freeze(t=None):
    """Stop the clock at `t` (default: the current time)."""
    global _frozen
    _frozen = float(now() if t is None else t)
    return _frozen


def set(t):  # noqa: A001 - name requested by the capture API (dt_clock.set)
    """Jump to `t`. Frozen: becomes the frozen value. Running: the clock continues from `t`."""
    global _frozen, _offset
    t = float(t)
    if _frozen is not None:
        _frozen = t
    else:
        _offset = t - time.monotonic()
    return t


def advance(dt):
    """Move the clock forward by `dt` seconds."""
    global _frozen, _offset
    if _frozen is not None:
        _frozen += float(dt)
    else:
        _offset += float(dt)
    return now()


def release():
    """Run again, continuing from the frozen value (time stays continuous, no jump back to wall time)."""
    global _frozen, _offset
    if _frozen is None:
        return now()
    t = _frozen
    _offset = t - time.monotonic()
    _frozen = None
    return t


def reset():
    """Back to plain time.monotonic() (offset 0, running). For tests."""
    global _frozen, _offset
    _frozen = None
    _offset = 0.0
