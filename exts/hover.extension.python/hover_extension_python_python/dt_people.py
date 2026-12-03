"""People detection in the CCTV camera views of the twin (SIMULATED computer vision; maths in people_view.py).

* Looking through one of the 12 virtual CCTV cameras (dashboard Overview > Cameras, `dt_cctv.active()`), the people in view get
  a 2D bounding box - like the output of a person detector on that camera's video. NO other camera shows them: Cam 1 / 2 / 3, the
  shelf views and the free camera have no detections, and a CCTV camera that was moved (mouse navigation inside the view) is not
  the approved camera any more and has none either.
* Which people: the shoppers that are DRAWN as animated figures (dt_heatmap `_fig_ids`) and only while the Shoppers layer is on -
  a flat disc is not a person, a hidden person is not detected. Their position is the DRAWN position (ShopSim.draw_pos, with
  the collision-avoidance offset), so the box follows the figure, not the simulation's invisible centre point.
* Each camera sees what it can see: 1 .. 18 m range, fixtures hide people (partly: the box then starts higher up), people that
  are mostly outside the image or behind nearer people are not detected (people_view.py).
* The boxes go to the dashboard as their own message "dtDetections" ~10 times a second (the 1 s dtState would make moving people
  lag): {seq, camera, t, people:[{id, x, y, w, h, occ, d}]} - x / y / w / h are fractions of the rendered frame. The dashboard
  draws them over the video and only for the camera it asked for. Nothing is written to the stage.
"""

import builtins
import time

import carb
import numpy as np

from . import cctv_layout, cctv_scene, dt_clock, dt_environment, people_view, perf_monitor

_GLOBAL_HANDLE = "_dt_people_instance"
TICK_S = 0.1


def _log(msg):
    if msg.startswith("ERROR "):
        carb.log_error(f"[dt_people] {msg[6:]}")
    else:
        carb.log_warn(f"[dt_people] {msg}")


def _heatmap():
    from . import dt_heatmap

    inst = getattr(builtins, dt_heatmap._GLOBAL_HANDLE, None)
    return inst if inst is not None and getattr(inst, "_running", False) else None


class DTPeople:
    def __init__(self, on=True):
        self.on = bool(on)
        self.records = cctv_scene.camera_records()
        self.cams = cctv_layout.make_cameras()
        self.maps = self._build_maps()
        self._running = False
        self._sub = None
        self._last_tick = 0.0
        self._seq = 0
        self._pending = None
        self._sent_cam = "unset"       # camera id of the last posted message (None = "no CCTV camera")
        self._count = 0
        self._logged = set()

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        self._sub = dt_environment._subscribe_update(self._on_update)
        self._running = True
        _log(f"started ({'on' if self.on else 'off'}; people are detected through the 12 CCTV cameras only)")

    def stop(self):
        self._running = False
        dt_environment._release(self._sub)
        self._sub = None
        self._pending = None

    def set_on(self, on):
        self.on = bool(on)
        self._sent_cam = "unset"       # the next tick tells the dashboard (an empty list when off)
        _log(f"people detection {'on' if self.on else 'off'}")

    def pop_message(self):
        """The newest unsent dtDetections payload, once (the bridge sends it), else None."""
        msg, self._pending = self._pending, None
        return msg

    def state(self):
        return {"on": self.on, "camera": None if self._sent_cam in ("unset", None) else self._sent_cam, "count": self._count}

    # ---------------------------------------------------------------- helpers
    def _build_maps(self):
        """Occluder rasters like CctvSimulator builds them (same fixtures, same heights); None when the cache is missing."""
        occ = cctv_layout.load_occluders()
        if not occ:
            return None
        xs = [o[2][0] for o in occ] + [o[2][2] for o in occ] + [c.pos[0] for c in self.cams]
        ys = [o[2][1] for o in occ] + [o[2][3] for o in occ] + [c.pos[1] for c in self.cams]
        return cctv_layout.occluder_maps(occ, (min(xs) - 5.0, min(ys) - 5.0, max(xs) + 5.0, max(ys) + 5.0))

    @staticmethod
    def _viewport():
        try:
            from omni.kit.viewport.utility import get_active_viewport_window

            vw = get_active_viewport_window()
            return vw.viewport_api if vw is not None else None
        except Exception:
            return None

    def _log_once(self, msg):
        if msg not in self._logged:
            self._logged.add(msg)
            _log(msg)

    def _post(self, camera, people):
        self._seq += 1
        self._count = len(people)
        self._sent_cam = camera
        self._pending = {"seq": self._seq, "camera": camera, "t": round(dt_clock.now(), 2), "people": people}

    # ---------------------------------------------------------------- per tick
    def _on_update(self, *_):
        if not self._running:
            return
        now = dt_clock.now()
        if now - self._last_tick < TICK_S:
            return
        self._last_tick = now
        t0 = time.perf_counter()
        try:
            self._tick()
        except Exception as exc:
            self._log_once(f"ERROR people detection failed: {exc}")
            self._post(None, [])
        perf_monitor.record("people", time.perf_counter() - t0)

    def _tick(self):
        from . import dt_cctv

        cctv = dt_cctv.get()
        active = cctv.active() if (self.on and cctv is not None) else None
        vp = self._viewport() if active is not None else None
        cam, matrix, to_uv, u = None, None, None, 100.0
        if vp is not None:
            idx = next((i for i, r in enumerate(self.records) if r["id"] == active), None)
            if idx is not None:
                cam = self.cams[idx]
                view_t = vp.transform                                   # camera -> world, row-vector convention
                eye = view_t.ExtractTranslation()
                hm = _heatmap()
                u = float(hm.lay.units_per_m) if hm is not None and hm.lay is not None else 100.0
                forward = (-float(view_t[2][0]), -float(view_t[2][1]), -float(view_t[2][2]))
                if not people_view.pose_matches(cam, (eye[0] / u, eye[1] / u, eye[2] / u), forward):
                    self._log_once(f"{active}: the camera is not at its approved pose (moved with the mouse) - no detections")
                    cam = None
                else:
                    matrix = np.array([[float(vp.world_to_ndc[i][j]) for j in range(4)] for i in range(4)])
        if cam is None:                                                  # not a CCTV camera: nothing, said once per change
            if self._sent_cam != "unset" and self._sent_cam is None:
                return
            self._post(None, [])
            return

        def project(points):                                             # metres -> image fractions (v down), NaN behind
            p = np.asarray(points, float) * u
            clip = np.c_[p, np.ones(len(p))] @ matrix
            out = np.full((len(p), 2), np.nan)
            for k, c in enumerate(clip):
                if c[3] <= 1e-9:
                    continue
                uv = vp.map_ndc_to_texture((c[0] / c[3], c[1] / c[3]))[0]
                out[k] = (uv[0], 1.0 - uv[1])
            return out

        self._post(active, people_view.people_boxes(project, cam, self.maps, self._people()))

    def _people(self):
        """[(id, x_m, y_m)] of the shoppers drawn as figures right now (empty when the Shoppers layer is off)."""
        hm = _heatmap()
        if hm is None or hm.sim is None or hm.lay is None or not hm._show.get("customers", True):
            return []
        ids = getattr(hm, "_fig_ids", None) or frozenset()
        if not ids:
            return []
        u = float(hm.lay.units_per_m)
        out = []
        for c in hm.sim.customers:
            if c.id in ids:
                p = hm.sim.draw_pos(c)                                   # where the figure is drawn
                w = hm.lay.world(p[0], p[1], 0.0)
                out.append((c.id, float(w[0]) / u, float(w[1]) / u))
        return out


# ------------------------------------------------------------------ single global instance
def get():
    inst = getattr(builtins, _GLOBAL_HANDLE, None)
    return inst if inst is not None and inst._running else None


def start(on=True):
    stop()
    inst = DTPeople(on)
    inst.start()
    setattr(builtins, _GLOBAL_HANDLE, inst)
    return inst


def is_on():
    """True while people detection is running and switched on."""
    inst = get()
    return bool(inst is not None and inst.on)


def set_on(on):
    inst = get()
    if inst is None:
        _log("ignored: people detection is not running")
        return False
    inst.set_on(on)
    return True


def stop():
    inst = getattr(builtins, _GLOBAL_HANDLE, None)
    if inst is not None:
        try:
            inst.stop()
        finally:
            try:
                delattr(builtins, _GLOBAL_HANDLE)
            except AttributeError:
                pass
