"""The 12 virtual CCTV cameras as REAL USD cameras in the twin (geometry in cctv_scene.py, layout in cctv_layout.py).

Everything is built ONCE in the SESSION layer under /DT_Cctv (never in the user's USD) and removed by stop():
    /DT_Cctv/Looks/...            OmniPBR materials (dark grey body, mid grey pole, red status light, yellow cone)
    /DT_Cctv/C<n>                 Xform at the camera position (stage units)
        Body                      Xform = camera orientation; Lens (cylinder), Housing (cube), Led (red sphere)
            Cam                   UsdGeom.Camera, 16:9, hFOV 90 deg (focal 18 mm / aperture 36 mm), identity under Body
        Mount                     world-aligned: Stem (cylinder), Ball, Plate - a short pole above the housing
    /DT_Cctv/Cones/C<n>           thin cube bars = view cone (4 apex lines + the floor / range outline), whole group
                                  hidden by ONE visibility attribute on /DT_Cctv/Cones (shown only on request)
Bodies are always visible (cctv_bodies = on) unless switched off explicitly (set_bodies / dtCommand cctv_bodies).

ONE camera renders at a time: set_view() only changes the active viewport's camera path (viewport_api.camera_path, the
same mechanism the Camera 1 / 2 / 3 buttons use); inactive cameras are plain prims and cost nothing. The previous camera
path is remembered and restored by set_view(None). Which camera is active is always read back from the viewport, so
the Camera 1 / 2 / 3 buttons (which set the viewport back to /OmniverseKit_Persp) never leave a stale state.
"""

import builtins

import carb
import omni.kit.app
import omni.usd
from omni.kit.viewport.utility import get_active_viewport_window
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, Vt

from . import cctv_layout, cctv_scene

_GLOBAL_HANDLE = "_dt_cctv_instance"
ROOT = "/DT_Cctv"
PERSP = "/OmniverseKit_Persp"      # = dt_heatmap._PERSP: where the viewport returns when there is nothing to restore
CHECK_S = 1.0                      # stage check period (rebuild after a stage change)
BODY_SCALE = cctv_scene.BODY_SCALE  # setting cctv_body_scale
SHOW_BODIES = True                 # setting cctv_bodies
BODY_RGB, POLE_RGB, LED_RGB, CONE_RGB = (0.07, 0.07, 0.08), (0.30, 0.31, 0.33), (1.0, 0.05, 0.03), (1.0, 0.75, 0.0)
LED_GLOW, CONE_GLOW, CONE_OPACITY = 1500.0, 250.0, 0.6


def _log(msg):
    if msg.startswith("ERROR "):
        carb.log_error(f"[dt_cctv] {msg[6:]}")
    else:
        carb.log_warn(f"[dt_cctv] {msg}")


def _subscribe_update(fn):
    try:
        import carb.eventdispatcher

        return carb.eventdispatcher.get_eventdispatcher().observe_event(
            observer_name="dt_cctv.update", event_name=omni.kit.app.GLOBAL_EVENT_UPDATE, on_event=fn)
    except Exception:
        return omni.kit.app.get_app().get_update_event_stream().create_subscription_to_pop(fn, name="dt_cctv.update")


def _release(sub):
    for name in ("unsubscribe", "reset"):
        m = getattr(sub, name, None)
        if callable(m):
            try:
                m()
            except Exception:
                pass
            return


def _heatmap():
    from . import dt_heatmap

    inst = getattr(builtins, dt_heatmap._GLOBAL_HANDLE, None)
    return inst if inst is not None and getattr(inst, "_running", False) else None


def cam_path(rec):
    return f"{ROOT}/{rec['id']}/Body/Cam"


class DTCctv:
    def __init__(self):
        self.records = cctv_scene.camera_records()
        self._paths = {cam_path(r): r["id"] for r in self.records}
        self._footprints = {r["id"]: cctv_scene.footprint_xy(r) for r in self.records}   # static: computed once
        self._sub = None
        self._running = False
        self._stage_key = None
        self._built_floor = None
        self._last_check = float("-inf")
        self._cones = False
        self._bodies = SHOW_BODIES
        self._prev = None               # viewport camera path before the first CCTV view (restored by set_view(None))
        self._logged = set()

    # ---------------------------------------------------------------- lifecycle
    def start(self):
        self._running = True
        self._sub = _subscribe_update(self._on_update)
        _log(f"started - {len(self.records)} virtual cameras as USD cameras under {ROOT} (session layer)")

    def stop(self):
        self._running = False
        _release(self._sub)
        self._sub = None
        try:
            vp = self._viewport()
            if vp is not None and str(vp.camera_path) in self._paths:
                self.restore()
        except Exception:
            pass
        try:
            stage = omni.usd.get_context().get_stage()
            if stage is not None and stage.GetPrimAtPath(ROOT):
                with Usd.EditContext(stage, stage.GetSessionLayer()):
                    stage.RemovePrim(ROOT)
        except Exception as exc:
            _log(f"could not remove {ROOT}: {exc}")
        _log("stopped")

    def _log_once(self, msg):
        if msg not in self._logged:
            self._logged.add(msg)
            _log(msg)

    # ---------------------------------------------------------------- build (once per stage)
    def _on_update(self, *_):
        if not self._running:
            return
        import time

        now = time.monotonic()
        if now - self._last_check < CHECK_S:
            return
        self._last_check = now
        try:
            self.ensure_built()
        except Exception as exc:
            self._log_once(f"ERROR building {ROOT} failed: {exc}")

    def _floor(self):
        hm = _heatmap()
        lay = getattr(hm, "lay", None) if hm is not None else None
        return float(lay.floor) if lay is not None else 0.0

    def ensure_built(self):
        """Build /DT_Cctv when the stage is new (or the floor height became known). True if the prims exist."""
        stage = omni.usd.get_context().get_stage()
        if stage is None:
            return False
        key = stage.GetRootLayer().identifier
        floor = self._floor()
        if key == self._stage_key and floor == self._built_floor and stage.GetPrimAtPath(ROOT):
            return True
        if key != self._stage_key:
            self._prev = None
        self._stage_key = key
        self._built_floor = floor
        if UsdGeom.GetStageUpAxis(stage) != UsdGeom.Tokens.z:
            self._log_once("stage is not Z-up - CCTV cameras not built")
            return False
        self._build(stage, floor)
        return True

    @staticmethod
    def _omnipbr(stage, path, rgb, glow=0.0, opacity=None):
        mat = UsdShade.Material.Define(stage, path)
        shader = UsdShade.Shader.Define(stage, path + "/Shader")
        shader.SetSourceAsset(Sdf.AssetPath("OmniPBR.mdl"), "mdl")
        shader.SetSourceAssetSubIdentifier("OmniPBR", "mdl")
        inputs = [
            ("diffuse_color_constant", Sdf.ValueTypeNames.Color3f, Gf.Vec3f(*rgb)),
            ("reflection_roughness_constant", Sdf.ValueTypeNames.Float, 0.6),
            ("specular_level", Sdf.ValueTypeNames.Float, 0.2),
            ("enable_emission", Sdf.ValueTypeNames.Bool, glow > 0),
            ("emissive_color", Sdf.ValueTypeNames.Color3f, Gf.Vec3f(*rgb)),
            ("emissive_intensity", Sdf.ValueTypeNames.Float, float(glow)),
        ]
        if opacity is not None:
            inputs += [("enable_opacity", Sdf.ValueTypeNames.Bool, True),
                       ("opacity_constant", Sdf.ValueTypeNames.Float, float(opacity))]
        for name, vtype, value in inputs:
            shader.CreateInput(name, vtype).Set(value)
        out = shader.CreateOutput("out", Sdf.ValueTypeNames.Token)
        for o in ("surface", "displacement", "volume"):
            mat.CreateOutput(f"mdl:{o}", Sdf.ValueTypeNames.Token).ConnectToSource(out)
        return mat

    @staticmethod
    def _no_shadow(gprim):
        gprim.GetPrim().CreateAttribute("primvars:doNotCastShadows", Sdf.ValueTypeNames.Bool).Set(True)

    @staticmethod
    def _set_matrix(prim, rows):
        xf = UsdGeom.Xformable(prim)
        xf.ClearXformOpOrder()
        xf.AddTransformOp().Set(Gf.Matrix4d(rows))

    def _shape(self, stage, path, spec, mat):
        kind = spec["kind"]
        if kind == "cube":
            g = UsdGeom.Cube.Define(stage, path)
            g.CreateSizeAttr().Set(1.0)
            xf = UsdGeom.Xformable(g)
            xf.AddTranslateOp().Set(Gf.Vec3d(*spec["center"]))
            xf.AddScaleOp().Set(Gf.Vec3f(*spec["size"]))
        elif kind == "cylinder":
            g = UsdGeom.Cylinder.Define(stage, path)
            g.CreateAxisAttr().Set("Z")
            g.CreateRadiusAttr().Set(spec["radius"])
            g.CreateHeightAttr().Set(spec["height"])
            UsdGeom.Xformable(g).AddTranslateOp().Set(Gf.Vec3d(*spec["center"]))
        else:
            g = UsdGeom.Sphere.Define(stage, path)
            g.CreateRadiusAttr().Set(spec["radius"])
            UsdGeom.Xformable(g).AddTranslateOp().Set(Gf.Vec3d(*spec["center"]))
        self._no_shadow(g)
        UsdShade.MaterialBindingAPI.Apply(g.GetPrim()).Bind(mat)
        return g

    def _bar(self, stage, path, p0, p1, thickness, mat, cylinder=False):
        """Thin bar between two points (unit cube / cylinder placed by cctv_scene.segment_matrix)."""
        if cylinder:
            g = UsdGeom.Cylinder.Define(stage, path)
            g.CreateAxisAttr().Set("Z")
            g.CreateRadiusAttr().Set(0.5)
            g.CreateHeightAttr().Set(1.0)
        else:
            g = UsdGeom.Cube.Define(stage, path)
            g.CreateSizeAttr().Set(1.0)
        self._set_matrix(g.GetPrim(), cctv_scene.segment_matrix(p0, p1, thickness, thickness))
        self._no_shadow(g)
        UsdShade.MaterialBindingAPI.Apply(g.GetPrim()).Bind(mat)
        return g

    def _build(self, stage, floor):
        upm = 1.0 / (UsdGeom.GetStageMetersPerUnit(stage) or 0.01)
        lens = cctv_scene.usd_lens()
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            if stage.GetPrimAtPath(ROOT):
                stage.RemovePrim(ROOT)
            UsdGeom.Xform.Define(stage, ROOT)
            body_m = self._omnipbr(stage, f"{ROOT}/Looks/Body", BODY_RGB)
            pole_m = self._omnipbr(stage, f"{ROOT}/Looks/Pole", POLE_RGB)
            led_m = self._omnipbr(stage, f"{ROOT}/Looks/Led", LED_RGB, LED_GLOW)
            cone_m = self._omnipbr(stage, f"{ROOT}/Looks/Cone", CONE_RGB, CONE_GLOW, CONE_OPACITY)
            cones_root = UsdGeom.Xform.Define(stage, f"{ROOT}/Cones")
            for rec in self.records:
                cid = rec["id"]
                top = f"{ROOT}/{cid}"
                m = cctv_scene.camera_matrix(rec["x_m"], rec["y_m"], rec["height_m"], rec["yaw_deg"], rec["pitch_deg"],
                                             upm, floor)
                root = UsdGeom.Xform.Define(stage, top)
                root.GetPrim().SetCustomDataByKey("dt:camera", rec["name"])
                UsdGeom.Xformable(root).AddTranslateOp().Set(Gf.Vec3d(*m[3][:3]))
                body = UsdGeom.Xform.Define(stage, top + "/Body")
                self._set_matrix(body.GetPrim(), cctv_scene.orientation_matrix(rec["yaw_deg"], rec["pitch_deg"]))
                for name, spec in cctv_scene.body_parts(upm, BODY_SCALE).items():
                    self._shape(stage, f"{top}/Body/{name}", spec, led_m if name == "Led" else body_m)
                cam = UsdGeom.Camera.Define(stage, top + "/Body/Cam")
                self._set_matrix(cam.GetPrim(), cctv_scene.IDENTITY)
                cam.CreateProjectionAttr().Set(UsdGeom.Tokens.perspective)
                cam.CreateFocalLengthAttr().Set(lens["focal_length"])
                cam.CreateHorizontalApertureAttr().Set(lens["h_aperture"])
                cam.CreateVerticalApertureAttr().Set(lens["v_aperture"])
                cam.CreateClippingRangeAttr().Set(Gf.Vec2f(cctv_scene.CLIP_NEAR_M * upm, cctv_scene.CLIP_FAR_M * upm))
                UsdGeom.Xform.Define(stage, top + "/Mount")
                if cctv_scene.is_wall(rec):      # wall bracket: horizontal arm + plate (see cctv_scene.wall_mount_parts)
                    wp = cctv_scene.wall_mount_parts(rec["yaw_deg"], rec["pitch_deg"], upm, BODY_SCALE)
                    a0, a1 = wp["arm"]
                    self._bar(stage, top + "/Mount/Stem", a0, a1, 2 * wp["arm_radius"], pole_m, cylinder=True)
                    self._shape(stage, top + "/Mount/Ball", {"kind": "sphere", "center": wp["ball_center"],
                                                             "radius": wp["ball_radius"]}, pole_m)
                    q0, q1 = wp["plate"]
                    self._bar(stage, top + "/Mount/Plate", q0, q1, wp["plate_size"][0], pole_m)
                else:
                    mp = cctv_scene.mount_parts(rec["yaw_deg"], rec["pitch_deg"], upm, BODY_SCALE)
                    s0, s1 = mp["stem"]
                    self._bar(stage, top + "/Mount/Stem", s0, s1, 2 * mp["stem_radius"], pole_m, cylinder=True)
                    self._shape(stage, top + "/Mount/Ball", {"kind": "sphere", "center": mp["ball_center"],
                                                             "radius": mp["ball_radius"]}, pole_m)
                    self._shape(stage, top + "/Mount/Plate", {"kind": "cube", "center": mp["plate_center"],
                                                              "size": mp["plate_size"]}, pole_m)
                # view cone: absolute store coordinates -> stage units (the Cones groups sit at the world origin)
                grp = f"{ROOT}/Cones/{cid}"
                UsdGeom.Xform.Define(stage, grp)
                for i, (p0, p1) in enumerate(cctv_scene.cone_edges(rec)):
                    a = (p0[0] * upm, p0[1] * upm, floor + p0[2] * upm)
                    b = (p1[0] * upm, p1[1] * upm, floor + p1[2] * upm)
                    self._bar(stage, f"{grp}/E{i:02d}", a, b, cctv_scene.CONE_BAR_M * upm, cone_m)
            self._set_visible(cones_root.GetPrim(), self._cones)
            for rec in self.records:
                self._set_visible(stage.GetPrimAtPath(f"{ROOT}/{rec['id']}"), self._bodies)
        _log(f"built {len(self.records)} cameras (body scale x{BODY_SCALE:g}, floor {floor:g}, {upm:g} units/m)")

    @staticmethod
    def _set_visible(prim, on):
        img = UsdGeom.Imageable(prim)
        if on:
            img.MakeVisible()
        else:
            img.MakeInvisible()

    # ---------------------------------------------------------------- toggles
    def set_cones(self, on):
        """Show / hide all 12 view cones (one visibility attribute on /DT_Cctv/Cones)."""
        self._cones = bool(on)
        stage = omni.usd.get_context().get_stage()
        prim = stage.GetPrimAtPath(f"{ROOT}/Cones") if stage is not None else None
        if prim:
            with Usd.EditContext(stage, stage.GetSessionLayer()):
                self._set_visible(prim, self._cones)

    def set_bodies(self, on):
        """Show / hide the 12 camera bodies (explicit user request only; default visible)."""
        self._bodies = bool(on)
        stage = omni.usd.get_context().get_stage()
        if stage is None or not stage.GetPrimAtPath(ROOT):
            return
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            for rec in self.records:
                prim = stage.GetPrimAtPath(f"{ROOT}/{rec['id']}")
                if prim:
                    self._set_visible(prim, self._bodies)

    # ---------------------------------------------------------------- viewport camera
    @staticmethod
    def _viewport():
        vw = get_active_viewport_window()
        return vw.viewport_api if vw is not None else None

    def active(self):
        """Id of the camera the viewport looks through ('C3'), None for any other camera."""
        try:
            vp = self._viewport()
            return self._paths.get(str(vp.camera_path)) if vp is not None else None
        except Exception:
            return None

    def set_view(self, key):
        """Make the viewport look through CCTV camera `key` (id or full name); None = back to the previous camera.
        Only the viewport's camera path changes. Returns True on success, False (logged once) when the camera stays
        as it was."""
        if key is None:
            return self.restore()
        rec = cctv_scene.find_camera(key, self.records)
        if rec is None:
            self._log_once(f"unknown camera {key!r}")
            return False
        try:
            if not self.ensure_built():
                self._log_once("cctv_view ignored: cameras not built (no stage)")
                return False
            stage = omni.usd.get_context().get_stage()
            vp = self._viewport()
            path = cam_path(rec)
            if vp is None or not stage.GetPrimAtPath(path):
                self._log_once(f"cctv_view {rec['id']} ignored: no viewport / camera prim")
                return False
            self._reset_pose(stage, rec)
            cur = str(vp.camera_path)
            if cur not in self._paths:
                self._prev = cur
            hm = _heatmap()
            if hm is not None:            # a running Camera 1 / 2 / 3 glide would keep writing to the perspective camera
                hm._rig.cancel()
                hm._rig.current = None
                hm._update_camera_ui()
            vp.camera_path = path
            self._hide_own_cone(stage, rec["id"])
            return True
        except Exception as exc:
            self._log_once(f"ERROR cctv_view {key!r} failed, camera unchanged: {exc}")
            return False

    def _hide_own_cone(self, stage, active_id):
        """Looking THROUGH a camera, its own cone bars start at the lens and fill the picture with yellow wedges: hide that
        camera's cone group while it is the active view, show the others (the whole group is still gated by set_cones)."""
        if stage is None:
            return
        try:
            with Usd.EditContext(stage, stage.GetSessionLayer()):
                for rec in self.records:
                    prim = stage.GetPrimAtPath(f"{ROOT}/Cones/{rec['id']}")
                    if prim:
                        # NOT MakeVisible(): it also force-shows the invisible parent /DT_Cctv/Cones, so every cone
                        # appeared after the first camera switch even with "View cones" off. 'inherited' follows the parent.
                        vis = UsdGeom.Imageable(prim).GetVisibilityAttr()
                        vis.Set(UsdGeom.Tokens.invisible if rec["id"] == active_id else UsdGeom.Tokens.inherited)
        except Exception as exc:
            self._log_once(f"hiding the active camera's cone failed: {exc}")

    def restore(self):
        """Viewport back to the camera it had before the first CCTV view (the perspective camera when unknown)."""
        try:
            vp = self._viewport()
            if vp is None:
                return False
            if str(vp.camera_path) not in self._paths:
                self._prev = None              # not looking through a CCTV camera: nothing to restore
                return True
            stage = omni.usd.get_context().get_stage()
            target = self._prev
            if not target or stage is None or not stage.GetPrimAtPath(target):
                target = PERSP
            vp.camera_path = target
            self._prev = None
            self._hide_own_cone(stage, None)
            return True
        except Exception as exc:
            self._log_once(f"ERROR restoring the previous camera failed: {exc}")
            return False

    def _reset_pose(self, stage, rec):
        """Navigating (mouse drag) while looking through a CCTV camera moves its prim: put pose + lens back."""
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            cam = UsdGeom.Camera(stage.GetPrimAtPath(cam_path(rec)))
            self._set_matrix(cam.GetPrim(), cctv_scene.IDENTITY)
            lens = cctv_scene.usd_lens()
            cam.GetFocalLengthAttr().Set(lens["focal_length"])
            cam.GetHorizontalApertureAttr().Set(lens["h_aperture"])
            cam.GetVerticalApertureAttr().Set(lens["v_aperture"])

    # ---------------------------------------------------------------- state for the dashboard
    def state(self):
        """dtState.cctv (docs/DASHBOARD_CONTRACT.md)."""
        hm = _heatmap()
        live = getattr(hm, "_live", None) if hm is not None else None
        out = {"active": self.active(), "cones": self._cones, "bodies": self._bodies,
               "range_m": cctv_layout.MAX_RANGE_M, "cameras": []}
        for k, rec in enumerate(self.records):
            fusion_state = None
            if live is not None:
                try:
                    fusion_state = live.fusion.camera_state(k, live.t)[0]
                except Exception:
                    fusion_state = None
            out["cameras"].append({"id": rec["id"], "name": rec["name"], "x_m": rec["x_m"], "y_m": rec["y_m"],
                                   "height_m": rec["height_m"], "yaw_deg": rec["yaw_deg"],
                                   "pitch_deg": rec["pitch_deg"], "hfov_deg": rec["hfov_deg"],
                                   "status": cctv_scene.status_from_fusion(fusion_state),
                                   "cone": self._footprints[rec["id"]]})
        lay = getattr(hm, "lay", None) if hm is not None else None
        if lay is not None and lay.grid is not None and abs(float(lay.units_per_m) - 100.0) < 0.01:
            out["bounds_m"] = [round(v / lay.units_per_m, 2) for v in lay.grid.b]
        return out


# ------------------------------------------------------------------ single global instance
def get():
    inst = getattr(builtins, _GLOBAL_HANDLE, None)
    return inst if inst is not None and inst._running else None


def start():
    stop()
    inst = DTCctv()
    inst.start()
    setattr(builtins, _GLOBAL_HANDLE, inst)
    return inst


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
