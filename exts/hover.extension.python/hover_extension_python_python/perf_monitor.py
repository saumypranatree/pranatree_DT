"""Performance readout + optional "fast" render profile (mainly for streaming).

    * Every LOG_S seconds: renderer FPS (viewport_api.fps - what the HUD shows), app-loop FPS, the longest
      gap between two app frames (stalls / freezes) and how long this extension's per-frame work took
      (modules call record()). Logged as "[perf] ..." and shown in Store Insights (summary()).
    * apply_profile("fast"): lighter RTX real-time settings (DLSS performance, no indirect diffuse / AO,
      cheaper reflections and sampled lighting). The previous values are restored by stop().
"""

import time

import carb
import carb.settings
import omni.kit.app

LOG_S = 5.0

# "fast" render profile: setting -> value. Only keys that exist in Kit 107 (omni.rtx.settings.core).
FAST_PROFILE = {
    "/rtx/post/dlss/execMode": 0,                               # DLSS: performance (render smaller, upscale)
    "/rtx/indirectDiffuse/enabled": False,                      # no bounced light (largest RT cost)
    "/rtx/ambientOcclusion/enabled": False,
    "/rtx/reflections/maxRoughness": 0.3,                       # ray-traced reflections only on shiny surfaces
    "/rtx/reflections/sampledLighting/samplesPerPixel": 1,
    "/rtx/directLighting/sampledLighting/samplesPerPixel": 1,   # 27 store lights -> sampled lighting
}

_sub = None
_saved = {}
_profile = "default"
_work = {}            # name -> [sum_s, max_s, count] within the current window
_window = None        # [t0, frames, max_gap, last_t]
_last = {}            # summary of the last window


def record(name, seconds):
    """Per-frame work time of a module (called from its update callback)."""
    w = _work.setdefault(name, [0.0, 0.0, 0])
    w[0] += seconds
    w[1] = max(w[1], seconds)
    w[2] += 1


def _viewport_fps():
    try:
        from omni.kit.viewport.utility import get_active_viewport

        vp = get_active_viewport()
        return float(vp.fps) if vp is not None else None
    except Exception:
        return None


def _on_update(*_):
    global _window, _last
    now = time.perf_counter()
    if _window is None:
        _window = [now, 0, 0.0, now]
        return
    _window[1] += 1
    _window[2] = max(_window[2], now - _window[3])
    _window[3] = now
    if now - _window[0] < LOG_S:
        return
    span = now - _window[0]
    render = _viewport_fps()
    work = {k: (v[0] / max(v[2], 1) * 1000.0, v[1] * 1000.0) for k, v in _work.items()}
    _last = {"render_fps": render, "app_fps": _window[1] / span, "max_gap_ms": _window[2] * 1000.0,
             "work": work, "profile": _profile}
    parts = ", ".join(f"{k} avg {a:.1f} / max {m:.0f} ms" for k, (a, m) in sorted(work.items()))
    carb.log_warn(f"[perf] render {render:.1f} FPS | app loop {_last['app_fps']:.0f} FPS | longest stall "
                  f"{_last['max_gap_ms']:.0f} ms | our work: {parts or '-'} | profile {_profile}"
                  if render is not None else f"[perf] app loop {_last['app_fps']:.0f} FPS (no viewport)")
    _work.clear()
    _window = [now, 0, 0.0, now]


def summary():
    """One line for Store Insights."""
    if not _last or _last.get("render_fps") is None:
        return "Render: measuring ..."
    r = _last["render_fps"]
    return (f"Render {r:.1f} FPS ({1000.0 / r:.0f} ms) | longest stall {_last['max_gap_ms']:.0f} ms | "
            f"profile {_last['profile']}") if r > 0 else "Render: -"


def apply_profile(name):
    """'fast' = FAST_PROFILE (previous values saved); anything else = keep the app's settings."""
    global _profile
    restore_profile()
    if name != "fast":
        _profile = "default"
        return
    settings = carb.settings.get_settings()
    for key, value in FAST_PROFILE.items():
        _saved[key] = settings.get(key)
        settings.set(key, value)
    _profile = "fast"
    carb.log_warn(f"[perf] render profile 'fast': {FAST_PROFILE}")


def restore_profile():
    global _profile
    settings = carb.settings.get_settings()
    for key, value in _saved.items():
        if value is not None:
            settings.set(key, value)
    _saved.clear()
    _profile = "default"


def start():
    global _sub, _window
    stop_monitor()
    _window = None
    try:
        import carb.eventdispatcher

        _sub = carb.eventdispatcher.get_eventdispatcher().observe_event(
            observer_name="perf_monitor.update", event_name=omni.kit.app.GLOBAL_EVENT_UPDATE, on_event=_on_update
        )
    except Exception:
        _sub = omni.kit.app.get_app().get_update_event_stream().create_subscription_to_pop(
            _on_update, name="perf_monitor.update"
        )


def stop_monitor():
    global _sub
    if _sub is not None:
        for name in ("unsubscribe", "reset"):
            m = getattr(_sub, name, None)
            if callable(m):
                try:
                    m()
                except Exception:
                    pass
                break
    _sub = None


def stop():
    stop_monitor()
    restore_profile()


class timed:
    """with perf_monitor.timed("heatmap.step"): ...  -> record() the block's duration."""

    def __init__(self, name):
        self.name = name

    def __enter__(self):
        self.t0 = time.perf_counter()

    def __exit__(self, *exc):
        record(self.name, time.perf_counter() - self.t0)
        return False
