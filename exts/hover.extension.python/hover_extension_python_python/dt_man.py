"""EXPERIMENT (branch experiment/animated-shoppers): ONE animated low-poly person instead of one shopper disc.

pxr only (no omni): runs in Kit and in the offline tests (tests/test_dt_man.py). Everything lives in the SESSION layer under
<root>/Man; nothing is written to the user's USD.

Two assets work (both a USD with SkelRoot + Skeleton + a SkelAnimation that is the WALK cycle):
  * 'Low Poly Walking Man' (Sketchfab FBX -> USD, Y up, forward +Z, root motion that is removed here, NO idle clip: a standing
    pose is derived as the average of the walk cycle, and its animation is NOT bound to the skeleton in the file).
  * Quaternius 'Ultimate Modular Males' characters (CC0) converted with scripts/convert_character.py: Z up, metres, forward -Y,
    in-place Walk already bound, plus an 'Idle_Neutral' clip in a second file (idle_asset).

How it works
  * The asset is REFERENCED once, scaled to height_m and rotated so its forward axis faces the shopper's heading (stage Z up,
    heading 0 = +X).
  * Every frame the shopper's position / heading move the Man xform. The walk PHASE advances with the DISTANCE walked
    (walk_pose.advance_phase), so the legs only move while he moves. When he stands still the pose eases (IDLE_BLEND_S) into
    the idle clip (or the averaged standing pose), which loops by time.
  * The pose is written as the DEFAULT value of the SkelAnimation rotations / translations in the session layer (stronger than
    the asset's time samples): the timeline never has to play. Confirmed in Isaac Sim for the first asset: the skeleton updates.
"""

import math

import numpy as np
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, UsdSkel, Vt

try:
    from . import walk_pose
except ImportError:  # offline tests import it as a top-level module
    import walk_pose

HEIGHT_M = 1.7                # figure height in the twin
STRIDE_M = 1.5                # walked distance per walk cycle
PHASE_STEP = 0.01             # rewrite the walk pose only when the phase moved this much
IDLE_PHASE_STEP = 0.02        # ... and the idle clip when ITS phase moved this much
MOVING_M_S = 0.15             # slower than this the figure counts as standing
IDLE_BLEND_S = 0.4            # seconds to ease between walking and standing
MIN_WRITE_S = 0.05            # write a figure's pose at most this often (20 Hz): the move / turn still follow every frame
FORWARD_FIX_DEG = 0.0         # tune if the figure walks sideways / backwards (added to the heading)


def read_clip(path):
    """(asset stage, skeleton animation prim, times, rotations (T, J, 4) w x y z, translations (T, J, 3), duration s)."""
    st = Usd.Stage.Open(path)
    if st is None:
        raise RuntimeError(f"animation asset not found: {path}")
    prims = [p for p in st.Traverse() if p.IsA(UsdSkel.Animation)]
    if not prims:
        raise RuntimeError(f"{path}: no SkelAnimation")
    anim = UsdSkel.Animation(prims[0])
    ts = anim.GetRotationsAttr().GetTimeSamples()
    if len(ts) < 2:
        raise RuntimeError(f"{path}: the SkelAnimation has no time samples")
    rots = np.array([[(q.GetReal(), *q.GetImaginary()) for q in anim.GetRotationsAttr().Get(t)] for t in ts])
    trans = np.array([[tuple(v) for v in anim.GetTranslationsAttr().Get(t)] for t in ts], dtype=np.float64)
    seconds = (ts[-1] - ts[0]) / max(st.GetTimeCodesPerSecond(), 1.0)
    return st, prims[0], np.array(ts, dtype=np.float64), rots, trans, seconds


def assign_figures(cids, customer_ids):
    """Which shopper each animated figure follows. cids: the shopper id per figure now (None = free); customer_ids: ids of the
    shoppers in the store, oldest first. A figure keeps his shopper while that one is in the store; a figure without a shopper
    takes the first shopper that has no figure. Returns the new list (None where there are fewer shoppers than figures)."""
    present = list(customer_ids)
    out, seen = [], set()
    for c in cids:
        keep = c in present and c not in seen
        out.append(c if keep else None)
        seen.add(c)
    free = [c for c in present if c not in out]
    for i, c in enumerate(out):
        if c is None and free:
            out[i] = free.pop(0)
    return out


_LOAD_CACHE = {}     # (asset, idle asset, forward) -> everything load() computes: many figures of one character read the files once


class WalkingMan:
    def __init__(self, asset_path, root_path, height_m=HEIGHT_M, stride_m=STRIDE_M, idle_asset=None, forward=None, name="Man",
                 phase0=0.0, colors=None):
        self.asset = asset_path
        self.name = name                 # prim name under root_path
        self.colors = dict(colors or {})  # material name -> (r, g, b): diffuse colour overrides (session layer), e.g. the T-shirt
        self.shaders = {}                # material name -> shader path relative to the asset's default prim (set by load)
        self._since = 99.0               # seconds since the last pose write
        self.idle_asset = idle_asset
        self.root = root_path
        self.height_m, self.stride_m = height_m, stride_m
        self.forward = forward           # asset-space forward axis (x, y, z); None = by up axis (Y up: +Z, Z up: -Y)
        self.times = self.rots = self.trans = None
        self.idle_clip = None            # (times, rots, trans) of the idle animation, None = averaged standing pose
        self.idle_seconds = 0.0
        self.anim_rel = None             # SkelAnimation path relative to the asset's default prim
        self.skel_rel = None             # Skeleton path relative to the asset's default prim
        self.asset_height = 0.0          # asset units
        self.drift = 0.0                 # root travel per cycle (asset units, along the axis it travels most)
        self.phase = phase0 % 1.0        # walk cycle phase 0..1 (figures start at different phases)
        self.idle_phase = (phase0 * 7.3) % 1.0   # idle clip phase 0..1
        self.idle_w = 1.0                # 0 = walking pose, 1 = standing pose (eased)
        self.idle = None                 # (rots (J, 4), trans (J, 3)) averaged standing pose (fallback)
        self._written = None             # key of the last written pose
        self._ops = None
        self._anim_path = None
        self._hidden = None              # visibility last authored (None = not yet)
        self._units_per_m = 100.0
        self._scale = 1.0
        self._up = (0.0, 1.0, 0.0)

    @property
    def prim_path(self):
        return f"{self.root}/{self.name}"

    # ------------------------------------------------------------------ asset (read once)
    _CACHED = ("times", "rots", "trans", "idle", "idle_clip", "idle_seconds", "anim_rel", "skel_rel", "asset_height", "drift",
               "shaders", "_up", "forward")

    def load(self):
        key = (self.asset, self.idle_asset, self.forward)
        if key in _LOAD_CACHE:
            for a, v in _LOAD_CACHE[key].items():
                setattr(self, a, v)
            return self
        self._load_files()
        _LOAD_CACHE[key] = {a: getattr(self, a) for a in self._CACHED}
        return self

    def _load_files(self):
        st, anim_prim, self.times, self.rots, trans, _ = read_clip(self.asset)
        self._up = (0.0, 1.0, 0.0) if UsdGeom.GetStageUpAxis(st) == UsdGeom.Tokens.y else (0.0, 0.0, 1.0)
        if self.forward is None:
            self.forward = (0.0, 0.0, 1.0) if self._up[1] else (0.0, -1.0, 0.0)
        default = st.GetDefaultPrim()
        if default is None:
            raise RuntimeError("walking man asset: no default prim")
        self.anim_rel = str(anim_prim.GetPath().MakeRelativePath(default.GetPath()))
        skels = [p for p in st.Traverse() if p.IsA(UsdSkel.Skeleton)]
        if not skels:
            raise RuntimeError("walking man asset: no Skeleton")
        self.skel_rel = str(skels[0].GetPath().MakeRelativePath(default.GetPath()))
        travel = np.abs(trans[-1, 0] - trans[0, 0])
        axis = int(np.argmax(travel))                                   # the root motion axis (nothing to remove if ~0)
        self.trans, self.drift = walk_pose.remove_root_drift(trans, axis=axis)
        self.idle = walk_pose.idle_pose(self.rots, self.trans)
        if self.idle_asset:
            _, _, t, r, tr, self.idle_seconds = read_clip(self.idle_asset)
            self.idle_clip = (t, r, tr)
        up = 1 if self._up[1] else 2
        cache = UsdGeom.BBoxCache(Usd.TimeCode.Default(), [UsdGeom.Tokens.default_, UsdGeom.Tokens.render])
        bbox_h = float(cache.ComputeWorldBound(default).ComputeAlignedRange().GetSize()[up])
        pts = []
        for p in st.Traverse():
            if p.IsA(UsdGeom.Mesh):
                M = UsdGeom.Xformable(p).ComputeLocalToWorldTransform(Usd.TimeCode.Default())
                pts.append([M.Transform(Gf.Vec3d(*v))[up] for v in UsdGeom.Mesh(p).GetPointsAttr().Get()])
        if not pts:
            raise RuntimeError("walking man asset: no geometry")
        flat = np.concatenate(pts)
        raw_h = float(flat.max() - flat.min())
        # the Sketchfab man has meshes in normalised units (the skeleton scales them), so its raw points are not a height;
        # the Quaternius characters are in real metres and the bounding box over-estimates them (rest pose arms)
        self.asset_height = raw_h if bbox_h > 0 and raw_h / bbox_h >= 0.5 else bbox_h
        if self.asset_height <= 0:
            raise RuntimeError("walking man asset: zero height")
        for p in st.Traverse():
            if p.IsA(UsdShade.Shader) and UsdShade.Shader(p).GetInput("diffuseColor"):
                mat = p.GetParent()
                self.shaders[mat.GetName()] = str(p.GetPath().MakeRelativePath(default.GetPath()))

    # ------------------------------------------------------------------ prims (created once)
    def _body_matrix(self):
        """Asset -> stage: scale, then the rotation that sends the asset's up axis to +Z and its forward axis to +X."""
        zs = np.array(self._up, dtype=np.float64)
        xs = np.array(self.forward, dtype=np.float64)
        xs = xs / np.linalg.norm(xs)
        ys = np.cross(zs, xs)
        rows = [[float(axis[i]) * self._scale for axis in (xs, ys, zs)] + [0.0] for i in range(3)]
        rows.append([0.0, 0.0, 0.0, 1.0])              # USD matrices are row-vector style: p' = p * M, columns = axes
        return Gf.Matrix4d(*[v for row in rows for v in row])

    def ensure(self, stage, units_per_m):
        """Create <root>/Man (translate + rotateZ) with a referenced Body child. Returns True when it had to be built."""
        if self.rots is None:
            self.load()
        man_path = self.prim_path
        existing = stage.GetPrimAtPath(man_path)
        if existing and existing.IsA(UsdGeom.Xform):
            return False
        if existing:                                   # a typeless leftover (e.g. from a half removed earlier build)
            with Usd.EditContext(stage, stage.GetSessionLayer()):
                stage.RemovePrim(man_path)
        self._units_per_m = float(units_per_m)
        self._scale = self.height_m * self._units_per_m / self.asset_height
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            man = UsdGeom.Xform.Define(stage, man_path)
            t = man.AddTranslateOp()
            r = man.AddRotateZOp()
            body = UsdGeom.Xform.Define(stage, man_path + "/Body")
            body.AddTransformOp().Set(self._body_matrix())
            body.GetPrim().GetReferences().AddReference(self.asset)
            # make sure the skeleton is bound to the animation (the Sketchfab asset has no skel:animationSource: UsdSkel
            # then shows the bind / T pose for every time; the converted Quaternius files are bound already)
            skel = stage.OverridePrim(f"{man_path}/Body/{self.skel_rel}")
            UsdSkel.BindingAPI.Apply(skel).CreateAnimationSourceRel().SetTargets(
                [Sdf.Path(f"{man_path}/Body/{self.anim_rel}")])
            for mat, rgb in self.colors.items():          # e.g. {"Material_004": (0.8, 0, 0)}: this figure's own colours
                rel = self.shaders.get(mat)
                shader = UsdShade.Shader(stage.GetPrimAtPath(f"{man_path}/Body/{rel}")) if rel else None
                if shader is None or not shader.GetPrim():
                    raise RuntimeError(f"{self.asset}: no material {mat!r} to colour (has {sorted(self.shaders)})")
                shader.GetInput("diffuseColor").Set(Gf.Vec3f(*[float(v) for v in rgb]))
        self._ops = (t.GetAttr(), r.GetAttr())
        self._anim_path = f"{man_path}/Body/{self.anim_rel}"
        self._written = None
        self._hidden = None
        return True

    def remove(self, stage):
        if stage is not None and stage.GetPrimAtPath(self.prim_path):
            with Usd.EditContext(stage, stage.GetSessionLayer()):
                stage.RemovePrim(self.prim_path)
        self._ops = self._anim_path = self._written = None
        self._hidden = None

    # ------------------------------------------------------------------ per frame
    def update(self, stage, pos, heading_rad, speed, dt):
        """pos: stage position (x, y, z) of the figure's feet; heading_rad: facing direction (0 = +X, counter-clockwise);
        speed: stage units / s (0 = standing: the legs stop); dt: seconds since the last call. pos None hides him."""
        man = stage.GetPrimAtPath(self.prim_path)
        if not man:
            return
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            img = UsdGeom.Imageable(man)
            if pos is None:
                if self._hidden is not True:
                    img.MakeInvisible()                # creates the visibility attribute with its schema type
                    self._hidden = True
                return
            if self._hidden is not False:
                img.MakeVisible()
                self._hidden = False
            if self._ops is None:                     # prims survived (e.g. extension reload): re-find the attributes
                xf = UsdGeom.Xformable(man).GetOrderedXformOps()
                self._ops = (xf[0].GetAttr(), xf[1].GetAttr())
                self._anim_path = f"{self.prim_path}/Body/{self.anim_rel}"
            self._ops[0].Set(Gf.Vec3d(*pos))
            self._ops[1].Set(math.degrees(heading_rad) + FORWARD_FIX_DEG)
            moving = speed > MOVING_M_S * self._units_per_m
            self.phase = walk_pose.advance_phase(self.phase, max(speed, 0.0) * dt if moving else 0.0,
                                                 self.stride_m * self._units_per_m)
            if self.idle_clip is not None and self.idle_seconds > 0:
                self.idle_phase = (self.idle_phase + dt / self.idle_seconds) % 1.0
            step = dt / IDLE_BLEND_S if IDLE_BLEND_S > 0 else 1.0
            target = 0.0 if moving else 1.0
            self.idle_w = target if abs(target - self.idle_w) <= step else self.idle_w + math.copysign(step, target - self.idle_w)
            key = (round(self.phase / PHASE_STEP) if self.idle_w < 1.0 else 0,
                   round(self.idle_phase / IDLE_PHASE_STEP) if (self.idle_w > 0.0 and self.idle_clip is not None) else 0,
                   round(self.idle_w * 50))
            self._since += dt
            if key != self._written and (self._written is None or self._since >= MIN_WRITE_S):
                self._write_pose(stage)
                self._written = key
                self._since = 0.0

    def _write_pose(self, stage):
        prim = stage.GetPrimAtPath(self._anim_path)
        if not prim:
            return
        if self.idle_w >= 1.0:
            rots, trans = self._idle_pose()
        else:
            rots, trans = walk_pose.pose_at(self.times, self.rots, self.trans, self.phase)
            if self.idle_w > 0.0:
                ri, ti = self._idle_pose()
                rots, trans = walk_pose.blend_pose(rots, trans, ri, ti, self.idle_w)
        anim = UsdSkel.Animation(prim)
        anim.GetRotationsAttr().Set(Vt.QuatfArray([Gf.Quatf(float(q[0]), Gf.Vec3f(float(q[1]), float(q[2]), float(q[3])))
                                                   for q in rots]))
        anim.GetTranslationsAttr().Set(Vt.Vec3fArray([Gf.Vec3f(*[float(v) for v in t]) for t in trans]))

    def _idle_pose(self):
        if self.idle_clip is None:
            return self.idle
        return walk_pose.pose_at(*self.idle_clip[:1], *self.idle_clip[1:], self.idle_phase)
