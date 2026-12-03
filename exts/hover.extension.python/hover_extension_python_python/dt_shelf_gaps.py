"""Empty space detection in the twin (SIMULATED computer vision; maths in shelf_gaps.py, projection in shelf_view.py, stage
reading in shelf_scan.py).

* set_on(True) (the "Empty space detection" button, shown on the dashboard's Shelves page only) does two things:
    1. scans every shelf once: where is empty board space and how many items fit in it (the list in the dashboard, the
       "Empty Space" row of the pinned info panel);
    2. waits until the viewport camera stands still, then takes a SNAPSHOT: the empty spaces of the ONE shelf the camera was
       sent to (the selected one; else the one it is aimed at), on the face the camera stands in front of, are projected into
       the camera's image: one 2D bounding box (x, y, w, h of the frame, like a detector's output) per space.
* The boxes are NOT drawn in the 3D scene. They go to the dashboard in dtState ("gaps.view") and are drawn over the video there.
* The switch turns itself OFF as soon as the camera moves (another shelf, another camera, any orbit): the inspection belongs to
  the view it was taken in. Press the button again to inspect the new view.
* Nothing is written to the stage.
"""

import builtins

import carb
import omni.usd
from pxr import UsdGeom

from . import dt_clock, dt_environment, shelf_gaps, shelf_scan, shelf_view

_GLOBAL_HANDLE = "_dt_shelf_gaps_instance"
SETTLE_S = 0.4            # the camera must stand still this long before the snapshot (a focus glide is over)
PENDING_MAX_S = 8.0       # give up (switch off) when the camera never settles
MOVED_TICKS = 1           # consecutive frames with a different view before the switch turns off (checked every frame)


def _log(msg):
    if msg.startswith("ERROR "):
        carb.log_error(f"[dt_shelf_gaps] {msg[6:]}")
    else:
        carb.log_warn(f"[dt_shelf_gaps] {msg}")


def _matrix(m):
    """Gf.Matrix4d -> nested list (row-vector convention, as the viewport gives it)."""
    return [[float(m[i][j]) for j in range(4)] for i in range(4)]


class DTShelfGaps:
    def __init__(self, data_file):
        self._data_file = data_file
        self.on = False
        self.results = {}            # shelf path -> shelf_gaps.ShelfResult
        self.skipped = []
        self.scanned_at = None
        self.view = None             # snapshot: {"matrix", "camera", "boxes", "visible"} or None
        self._running = False
        self._sub = None
        self._dirty = False
        self._last_m = None          # settling: last matrix seen and since when it did not change
        self._still_since = 0.0
        self._pending_since = 0.0
        self._moved = 0

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        self._sub = dt_environment._subscribe_update(self._on_update)
        self._running = True
        _log("started (switch off; press 'Empty space detection' in the dashboard to inspect the current camera view)")

    def stop(self):
        self._running = False
        dt_environment._release(self._sub)
        self._sub = None
        _log("stopped")

    def pop_dirty(self):
        """True once after the boxes became visible / hidden (the bridge then sends a state right away)."""
        d, self._dirty = self._dirty, False
        return d

    # ---------------------------------------------------------------- switch + scan + snapshot
    def set_on(self, on):
        on = bool(on)
        self.view = None
        self._last_m, self._moved = None, 0
        if on and not self.scan():
            on = False
        self.on = on
        self._pending_since = self._still_since = dt_clock.now()    # the snapshot follows when the camera stands still
        self._dirty = True
        _log(f"empty space detection {'ON (waiting for the camera to stand still)' if on else 'off'}")

    def _auto_off(self, reason):
        self.on = False
        self.view, self._last_m, self._moved = None, None, 0
        self._dirty = True
        _log(f"empty space detection off: {reason}")

    def _fixtures(self):
        """{path: type} of the shelves and produce stands of the data file."""
        import json

        try:
            with open(self._data_file, "r", encoding="utf-8") as f:
                objects = json.load(f).get("objects", {})
        except Exception as exc:
            _log(f"could not read {self._data_file}: {exc}")
            return {}
        return {p: e["type"] for p, e in objects.items() if isinstance(e, dict) and e.get("type") in ("shelf", "produce")}

    def scan(self):
        stage = omni.usd.get_context().get_stage()
        if stage is None:
            _log("scan: no stage open")
            return False
        try:
            fixtures = self._fixtures()
            self.results, levels, self.skipped = shelf_scan.scan_stage(stage, sorted(fixtures), fixtures)
        except Exception as exc:
            _log(f"ERROR scan failed: {exc}")
            return False
        self.scanned_at = dt_clock.now()
        total = sum(len(r.gaps) for r in self.results.values())
        missing = sum(r.missing for r in self.results.values())
        _log(f"scan: {len(self.results)} shelves, row levels {[round(z, 1) for z in levels]}, {total} empty spaces, "
             f"about {missing} items would fit" + (f"; not scanned (other shelf type): {self.skipped}" if self.skipped else ""))
        return True

    @staticmethod
    def _viewport():
        try:
            from omni.kit.viewport.utility import get_active_viewport_window

            vw = get_active_viewport_window()
            return vw.viewport_api if vw is not None else None
        except Exception:
            return None

    def snapshot(self):
        """Project the empty spaces into the image of the camera the viewport shows now (2D boxes, normalised to the frame)."""
        vp = self._viewport()
        stage = omni.usd.get_context().get_stage()
        if vp is None or stage is None:
            _log("snapshot: no viewport - no 2D boxes")
            return
        try:
            matrix = _matrix(vp.world_to_ndc)
            cam = vp.transform                                   # camera -> world (row-vector convention)
            t = cam.ExtractTranslation()
            eye = (float(t[0]), float(t[1]), float(t[2]))
            forward = (-float(cam[2][0]), -float(cam[2][1]), -float(cam[2][2]))   # the camera looks down its -Z
            shelf = self._selected_shelf() or shelf_view.pick_shelf(eye, forward, self.results)
            units_per_m = 1.0 / (UsdGeom.GetStageMetersPerUnit(stage) or 0.01)

            def to_uv(x, y):
                return vp.map_ndc_to_texture((x, y))[0]       # NDC -> position in the rendered frame (v up)

            boxes = shelf_view.view_boxes(matrix, eye, self.results, to_uv, units_per_m, only=shelf)
        except Exception as exc:
            _log(f"ERROR snapshot failed: {exc}")
            return
        self.view = {"matrix": matrix, "camera": str(vp.camera_path), "boxes": boxes, "visible": True, "shelf": shelf}
        self._moved = 0
        _log(f"snapshot of {self.view['camera']}: {len(boxes)} boxes on {shelf.rsplit('/', 1)[-1] if shelf else 'no shelf in view'}")

    def _selected_shelf(self):
        """The scanned shelf selected in the twin (clicking a shelf in the dashboard selects it), or None."""
        from . import twin_bridge

        for p in omni.usd.get_context().get_selection().get_selected_prim_paths():
            shelf = twin_bridge.resolve_fixture(str(p), self.results)
            if shelf:
                return shelf
        return None

    def _on_update(self, *_):
        if not self._running or not self.on:
            return
        now = dt_clock.now()
        try:                  # every frame: 16 numbers compared, so the boxes go as soon as the camera moves
            vp = self._viewport()
            if vp is None:
                return
            cur = _matrix(vp.world_to_ndc)
            if self.view is None:                                   # waiting for the camera to stand still
                if self._last_m is not None and shelf_view.same_view(self._last_m, cur):
                    if now - self._still_since >= SETTLE_S:
                        self.snapshot()
                        self._dirty = True
                        if self.view is None:
                            self._auto_off("no snapshot possible")
                else:
                    self._last_m, self._still_since = cur, now
                    if now - self._pending_since > PENDING_MAX_S:
                        self._auto_off("the camera did not stand still")
            elif shelf_view.same_view(self.view["matrix"], cur):
                self._moved = 0
            else:
                self._moved += 1
                if self._moved >= MOVED_TICKS:
                    self._auto_off("the camera moved")                # the inspection belongs to the view it was taken in
        except Exception as exc:
            _log(f"ERROR view check failed: {exc}")

    # ---------------------------------------------------------------- results for the panels / dashboard
    def summary(self, path):
        """{"count", "missing", "row_empty"} of a shelf, None while off / not scanned."""
        res = self.results.get(path) if self.on else None
        return shelf_gaps.shelf_summary(res) if res is not None else None

    def state(self, selected=None):
        """TwinGaps of the contract: switch, per-shelf counts, totals, the list of the selected shelf and the 2D boxes."""
        out = {"on": self.on}
        if not self.on:
            return out
        shelves = {p: shelf_gaps.shelf_summary(r) for p, r in self.results.items()}
        out["shelves"] = shelves
        out["total"] = {"gaps": sum(s["count"] for s in shelves.values()),
                        "missing": sum(s["missing"] for s in shelves.values()),
                        "shelves": sum(1 for s in shelves.values() if s["count"])}
        if self.skipped:
            out["skipped"] = list(self.skipped)
        res = self.results.get(selected) if selected else None
        if res is not None:
            out["selected"] = {"path": selected, **shelf_gaps.shelf_summary(res, detail=True)}
        v = self.view
        out["view"] = {"inspected": v is not None, "pending": v is None, "visible": bool(v and v["visible"]),
                       "camera": v["camera"] if v else None, "shelf": v["shelf"] if v else None,
                       "boxes": v["boxes"] if v and v["visible"] else []}
        return out


# ------------------------------------------------------------------ single global instance
def get():
    inst = getattr(builtins, _GLOBAL_HANDLE, None)
    return inst if inst is not None and inst._running else None


def start(data_file):
    stop()
    inst = DTShelfGaps(data_file)
    inst.start()
    setattr(builtins, _GLOBAL_HANDLE, inst)
    return inst


def set_on(on):
    inst = get()
    if inst is None:
        _log("ignored: empty space detection is not running")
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
