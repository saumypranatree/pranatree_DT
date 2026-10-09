"""Store lights dimmer -> brightness and electricity (placeholder lamp ratings). No omni / Kit imports: the model is
pure Python, the USD helpers use pxr only (imported inside them), so everything is unit tested without Isaac Sim
(tests/test_store_lights.py). dt_store_lights.py is the Kit side; dashboard/src/twin/lightsSim.ts is the same model
for the dashboard demo (?demo) - keep both in step.

Lamps: every USD lamp of the stage (SphereLight, RectLight, DiskLight, ... - not the sky dome, not the sun) + the
light-grid mesh /Root/SM_Light02 (a 'light' object of dt_data.json that is not a USD light). One dimmer drives them:

    level 0..100 %   (clamped; remembered across restarts in data/store_lights.json)
    power_w  = lamps x rated_w x (STANDBY_FRACTION + (1 - STANDBY_FRACTION) x level / 100)   while level > 0, else 0
    lumen    = lamps x lumen_per_lamp x level / 100
    rated_w = 60 W, lumen_per_lamp = 1200 lm (placeholders; dt_data.json "light_defaults" power_w / intensity_lm
    override them). Dashboard contract: STORE_LIGHTS in dashboard/src/twin/types.ts.

In the twin the USD lamps' `inputs:intensity` is set in the SESSION layer to (authored intensity x level / 100); level
100 = no override at all (the stage as authored). The authored value is read with the session layer ignored, so a
leftover override never becomes the new "100 %".
"""

import json
import math
import os

STANDBY_FRACTION = 0.05        # dimmable LED driver: share of the rated power drawn while on (level > 0)
RATED_W_PER_LAMP = 60.0        # placeholder rating per lamp (W)
LUMEN_PER_LAMP = 1200.0        # placeholder light output per lamp at 100 % (lm)
HISTORY_STEP_S = 5.0           # one power sample every 5 s ...
HISTORY_LEN = 360              # ... for 30 minutes


def clamp_level(value):
    """Dimmer value -> float 0..100. Raises ValueError for anything that is not a finite number."""
    if isinstance(value, bool):
        raise ValueError(f"bad dimmer level {value!r}")
    try:
        v = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"bad dimmer level {value!r}") from None
    if not math.isfinite(v):
        raise ValueError(f"bad dimmer level {value!r}")
    return max(0.0, min(100.0, v))


def power_factor(level):
    """Share of the rated power one lamp draws at `level` %."""
    level = clamp_level(level)
    return 0.0 if level <= 0.0 else STANDBY_FRACTION + (1.0 - STANDBY_FRACTION) * level / 100.0


class StoreLights:
    """Dimmer state + power / lumen + 30-minute power history. All times in seconds (any monotonic clock)."""

    def __init__(self, lamps=1, rated_w=RATED_W_PER_LAMP, lumen_per_lamp=LUMEN_PER_LAMP, level=100.0):
        self.lamps = int(lamps)
        self.rated_w = float(rated_w)
        self.lumen_per_lamp = float(lumen_per_lamp)
        self.level = clamp_level(level)
        self.history = []          # [(t, lighting_w, total_w)] every HISTORY_STEP_S
        self._last_sample = None

    def set_ratings(self, defaults):
        """dt_data.json "light_defaults" ({"power_w": .., "intensity_lm": ..}); missing / bad values keep theirs."""
        if not isinstance(defaults, dict):
            return
        for key, attr in (("power_w", "rated_w"), ("intensity_lm", "lumen_per_lamp")):
            v = defaults.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0:
                setattr(self, attr, float(v))

    def set_level(self, value):
        self.level = clamp_level(value)
        return self.level

    # ---------------------------------------------------------------- values now
    @property
    def lamp_power_w(self):
        return self.rated_w * power_factor(self.level)

    @property
    def power_w(self):
        return self.lamps * self.lamp_power_w

    @property
    def lumen(self):
        return self.lamps * self.lumen_per_lamp * self.level / 100.0

    @property
    def lamps_on(self):
        return self.lamps if self.level > 0 else 0

    # ---------------------------------------------------------------- history
    def sample_due(self, t):
        return self._last_sample is None or t - self._last_sample >= HISTORY_STEP_S

    def sample(self, t, other_w):
        """One history sample (when due): lighting power + total = `other_w` (all fixtures except lights) +
        lighting. Returns True if a sample was taken."""
        if not self.sample_due(t):
            return False
        self._last_sample = t
        light = self.power_w
        self.history.append((t, light, max(0.0, float(other_w)) + light))
        del self.history[:-HISTORY_LEN]
        return True

    # ---------------------------------------------------------------- output
    def state(self, t, with_history=False):
        """TwinState.store_lights (dashboard/src/twin/types.ts TwinStoreLights). history.t_s = time of each sample
        relative to this state (seconds, <= 0, oldest first)."""
        out = {
            "level_pct": round(self.level, 1),
            "lamps": self.lamps,
            "lamps_on": self.lamps_on,
            "rated_w_per_lamp": round(self.rated_w, 1),
            "power_w": round(self.power_w, 1),
            "lumen": int(round(self.lumen)),
        }
        if with_history:
            out["history"] = {
                "t_s": [round(h[0] - t, 1) for h in self.history],
                "lighting_w": [round(h[1], 1) for h in self.history],
                "total_w": [round(h[2], 1) for h in self.history],
            }
        return out

    # ---------------------------------------------------------------- remembered level
    def load(self, path):
        """Level from data/store_lights.json (missing / bad file: keep the current level). Returns True if read."""
        try:
            with open(path, "r", encoding="utf-8") as f:
                self.level = clamp_level(json.load(f)["level_pct"])
            return True
        except (OSError, ValueError, KeyError, TypeError):
            return False

    def save(self, path):
        data = {"_readme": "Store lights dimmer remembered by hover.extension.python (per user, not in git). "
                           "Delete the file to start at 100 %.",
                "level_pct": round(self.level, 1)}
        tmp = path + ".tmp"
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
                f.write("\n")
            os.replace(tmp, path)   # atomic: never a half-written file
            return True
        except OSError:
            return False


# ------------------------------------------------------------------ USD (pxr only, session layer)
def is_lamp(prim):
    """A USD light that lights the store: has the UsdLux light API and is not a dome (sky) or distant light (sun)."""
    from pxr import UsdLux

    try:
        light = prim.HasAPI(UsdLux.LightAPI) or prim.IsA(UsdLux.BoundableLightBase) or prim.IsA(UsdLux.NonboundableLightBase)
    except Exception:
        return False
    return bool(light) and not prim.IsA(UsdLux.DomeLight) and not prim.IsA(UsdLux.DistantLight)


def find_lamps(stage):
    """Prim paths of the stage's lamps (Kit's own /OmniverseKit_* prims and our session-layer /DT_* prims skipped)."""
    out = []
    for prim in stage.Traverse():
        path = str(prim.GetPath())
        if path.startswith("/OmniverseKit") or path.startswith("/DT_"):
            continue
        if is_lamp(prim):
            out.append(path)
    return out


def _intensity_attr(prim):
    from pxr import UsdLux

    return UsdLux.LightAPI(prim).GetIntensityAttr()


def authored_intensity(stage, path):
    """Intensity of a lamp as the stage file has it - opinions in the session layer (e.g. a dimmer override left by a
    previous run) are ignored. None if the prim is not there."""
    prim = stage.GetPrimAtPath(path)
    if not prim:
        return None
    attr = _intensity_attr(prim)
    session = stage.GetSessionLayer()
    try:
        for spec in attr.GetPropertyStack():
            if spec.layer == session:
                continue
            v = spec.default
            if v is not None:
                return float(v)
    except Exception:
        pass
    try:   # no opinion outside the session layer: the schema fallback
        fallback = prim.GetPrimDefinition().GetAttributeFallbackValue(attr.GetName())
        if fallback is not None:
            return float(fallback)
    except Exception:
        pass
    return 1.0


def apply_level(stage, originals, level):
    """Set every lamp in `originals` ({path: authored intensity}) to intensity x level / 100 in the SESSION layer.
    Level 100 removes the overrides instead (the stage as authored). Returns the number of lamps changed."""
    from pxr import Sdf, Usd

    level = clamp_level(level)
    if level >= 100.0:
        clear(stage, originals)
        return len(originals)
    n = 0
    with Sdf.ChangeBlock():
        with Usd.EditContext(stage, stage.GetSessionLayer()):
            for path, value in originals.items():
                prim = stage.GetPrimAtPath(path)
                if not prim or value is None:
                    continue
                _intensity_attr(prim).Set(float(value) * level / 100.0)
                n += 1
    return n


def clear(stage, paths):
    """Remove the dimmer's intensity overrides from the session layer (and prim specs left empty by that)."""
    from pxr import Sdf, UsdLux

    layer = stage.GetSessionLayer()
    name = UsdLux.Tokens.inputsIntensity
    with Sdf.ChangeBlock():
        for path in paths:
            spec = layer.GetPrimAtPath(path)
            if spec is None or name not in spec.properties:
                continue
            spec.RemoveProperty(spec.properties[name])
            # drop "over" specs that held nothing but our override (never the user's own session-layer content)
            while (spec is not None and spec.specifier == Sdf.SpecifierOver and not spec.properties
                   and not spec.nameChildren and not set(spec.ListInfoKeys()) - {"specifier"}):
                parent = spec.nameParent
                if parent:
                    del parent.nameChildren[spec.name]
                else:
                    del layer.rootPrims[spec.name]
                spec = parent if parent and parent.path != Sdf.Path.absoluteRootPath else None
