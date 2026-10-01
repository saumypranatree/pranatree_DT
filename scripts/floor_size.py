"""
Floor size highlight  -  Isaac Sim 5.0.0 (Kit 107)
Run in Window > Script Editor.

Measures the store floor of BUILDING_PRIM and highlights it in the viewport for SHOW_SECONDS:
    * the building's overall size (bounding box), printed to the Console
    * the main floor level = the height where the building has the most upward-facing surface
    * a see-through blue box over that floor, its outline, and labels with width, depth and area
The highlight is only drawn over the viewport (nothing is added to the USD) and disappears by itself.
Running the script again replaces the previous highlight.
"""

import asyncio
import builtins
import math

import carb
import numpy as np
import omni.ui as ui
import omni.usd
from omni.kit.viewport.utility import get_active_viewport_window
from omni.ui import scene as sc
from pxr import Usd, UsdGeom

BUILDING_PRIM = "/Root/SM_SMBuilding"
SHOW_SECONDS = 5.0
LAYOUT_SCALE = 2.0          # same screen-space correction as the other DT scripts
_HANDLE = "_dt_floor_size_instance"
_FRAME_ID = "dt_floor_size_frame"


def _rgba(hex_rgb, alpha=255):
    h = hex_rgb.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (alpha << 24) | (b << 16) | (g << 8) | r


C_FILL = _rgba("#2F9BFF", 70)
C_LINE = _rgba("#2F9BFF")
C_BG = _rgba("#15181C", 235)
C_TEXT = _rgba("#FFFFFF")


def measure_floor(stage, prim):
    """Returns dict with building size and floor rectangle / area (stage units + metres)."""
    mpu = UsdGeom.GetStageMetersPerUnit(stage) or 0.01
    z_up = UsdGeom.GetStageUpAxis(stage) == UsdGeom.Tokens.z
    a0, a1, up = (0, 1, 2) if z_up else (0, 2, 1)

    mesh = UsdGeom.Mesh(prim)
    pts = np.asarray(mesh.GetPointsAttr().Get(), dtype=np.float64)
    counts = np.asarray(mesh.GetFaceVertexCountsAttr().Get(), dtype=np.int64)
    idx = np.asarray(mesh.GetFaceVertexIndicesAttr().Get(), dtype=np.int64)
    M = np.array(UsdGeom.Xformable(prim).ComputeLocalToWorldTransform(Usd.TimeCode.Default()), dtype=np.float64)
    W = (np.c_[pts, np.ones(len(pts))] @ M)[:, :3]

    offsets = np.concatenate([[0], np.cumsum(counts)[:-1]])
    tris = []
    for c in np.unique(counts):
        if c < 3:
            continue
        o = offsets[counts == c]
        for k in range(1, c - 1):
            tris.append(np.stack([idx[o], idx[o + k], idx[o + k + 1]], axis=1))
    T = W[np.concatenate(tris)]

    nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    area = 0.5 * np.linalg.norm(nrm, axis=1)
    ok = area > 1e-9
    nz = np.zeros(len(T))
    nz[ok] = nrm[ok, up] / (2.0 * area[ok])
    flat_up = ok & (nz > 0.9) & (np.ptp(T[:, :, up], axis=1) < 0.02 / mpu)

    # main floor level: height (1 cm bins) with the largest upward-facing area
    h = T[flat_up, 0, up]
    a = area[flat_up]
    bins = np.round(h * mpu * 100.0).astype(np.int64)
    uniq, inv = np.unique(bins, return_inverse=True)
    level = uniq[np.argmax(np.bincount(inv, weights=a))]
    on_floor = np.zeros(len(T), dtype=bool)
    on_floor[np.nonzero(flat_up)[0][bins == level]] = True

    F = T[on_floor]
    fmin = F.reshape(-1, 3).min(0)
    fmax = F.reshape(-1, 3).max(0)
    bmin, bmax = W.min(0), W.max(0)
    return {
        "axes": (a0, a1, up),
        "mpu": mpu,
        "building_m": ((bmax - bmin) * mpu)[[a0, a1, up]],
        "floor_h": float(np.median(F[:, :, up])),
        "rect": (fmin[a0], fmin[a1], fmax[a0], fmax[a1]),
        "floor_m": ((fmax - fmin) * mpu)[[a0, a1]],
        "floor_area_m2": float(area[on_floor].sum() * mpu * mpu),
    }


def _label(lines, accent, pad=10, line_h=20):
    S = LAYOUT_SCALE
    width = max(len(t) * size * 0.62 for t, size in lines) + 2 * pad
    height = len(lines) * line_h + pad
    with sc.Transform(transform=sc.Matrix44.get_translation_matrix(0, height / 2.0 * S, 0)):
        sc.Rectangle(width=width * S, height=height * S, color=C_BG)
        sc.Rectangle(width=width * S, height=height * S, color=accent, wireframe=True, thickness=1.5)
    y = height - pad / 2.0 - line_h / 2.0
    for text, size in lines:
        with sc.Transform(transform=sc.Matrix44.get_translation_matrix((-width / 2.0 + pad) * S, y * S, 0)):
            sc.Label(text, color=C_TEXT, size=size, alignment=ui.Alignment.LEFT_CENTER)
        y -= line_h


class FloorHighlight:
    def __init__(self):
        self._vw = self._frame = self._view = None
        self._task = None

    def show(self):
        stage = omni.usd.get_context().get_stage()
        prim = stage.GetPrimAtPath(BUILDING_PRIM) if stage else None
        if not prim or not prim.IsA(UsdGeom.Mesh):
            carb.log_error(f"[floor_size] {BUILDING_PRIM} is not a mesh in the open stage")
            return
        info = measure_floor(stage, prim)
        bw, bd, bh = info["building_m"]
        fw, fd = info["floor_m"]
        print(f"Building size (m): {bw:.2f} x {bd:.2f}, height {bh:.2f}")
        print(f"Floor (m): {fw:.2f} x {fd:.2f} at height {info['floor_h'] * info['mpu']:.2f} m, "
              f"floor surface area {info['floor_area_m2']:.1f} m2")
        print(f"Floor rectangle in stage units (min_a, min_b, max_a, max_b): "
              f"{tuple(round(v, 1) for v in info['rect'])}")

        self._vw = get_active_viewport_window()
        if self._vw is None:
            return
        self._frame = self._vw.get_frame(_FRAME_ID)
        with self._frame:
            self._view = sc.SceneView()
        self._vw.viewport_api.add_scene_view(self._view)

        a0, a1, up = info["axes"]
        r0, r1, r2, r3 = info["rect"]
        lift = 0.03 / info["mpu"]

        def w(p, q, h=0.0):
            v = [0.0, 0.0, 0.0]
            v[a0], v[a1], v[up] = p, q, info["floor_h"] + lift + h
            return v

        with self._view.scene:
            with sc.Transform(transform=sc.Matrix44.get_translation_matrix(*w((r0 + r2) / 2, (r1 + r3) / 2))):
                sc.Rectangle(width=r2 - r0, height=r3 - r1, color=C_FILL, **({} if up == 2 else {"axis": 1}))
            corners = [(r0, r1), (r2, r1), (r2, r3), (r0, r3)]
            for k in range(4):
                sc.Line(w(*corners[k]), w(*corners[(k + 1) % 4]), color=C_LINE, thickness=4)
            labels = [
                (w((r0 + r2) / 2, r1), [(f"{fw:.2f} m", 16)]),
                (w(r2, (r1 + r3) / 2), [(f"{fd:.2f} m", 16)]),
                (w((r0 + r2) / 2, (r1 + r3) / 2, 1.0 / info["mpu"]),
                 [("STORE FLOOR", 16), (f"{fw:.2f} m x {fd:.2f} m", 14),
                  (f"Floor area: {info['floor_area_m2']:.0f} m²", 14),
                  (f"Building: {bw:.1f} x {bd:.1f} x {bh:.1f} m", 12)]),
            ]
            for pos, lines in labels:
                with sc.Transform(transform=sc.Matrix44.get_translation_matrix(*pos)):
                    with sc.Transform(look_at=sc.Transform.LookAt.CAMERA):
                        with sc.Transform(scale_to=sc.Space.SCREEN):
                            _label(lines, C_LINE)

        self._task = asyncio.ensure_future(self._hide_later())

    async def _hide_later(self):
        await asyncio.sleep(SHOW_SECONDS)
        self.clear()

    def clear(self):
        if self._task is not None and not self._task.done():
            self._task.cancel()
        self._task = None
        if self._view is not None:
            try:
                self._vw.viewport_api.remove_scene_view(self._view)
                self._view.scene.clear()
            except Exception:
                pass
        if self._frame is not None:
            try:
                self._frame.clear()
            except Exception:
                pass
        self._vw = self._frame = self._view = None


old = getattr(builtins, _HANDLE, None)
if old is not None:
    old.clear()
_hl = FloorHighlight()
setattr(builtins, _HANDLE, _hl)
_hl.show()
