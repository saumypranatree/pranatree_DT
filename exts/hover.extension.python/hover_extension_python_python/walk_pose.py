"""Pure numpy helpers to play a skeleton walk cycle from Python (no omni / pxr; unit tested in tests/test_walk_pose.py).

EXPERIMENT (branch experiment/animated-shoppers). The Kit side (dt_man.py) reads the SkelAnimation samples of the walking
man asset once, then every frame writes the pose for a PHASE (0..1 along the cycle) driven by the distance the shopper
walked - so the legs move only while the shopper moves and the feet do not slide much. No timeline play is needed.

Quaternions are (w, x, y, z) rows. Rotations (T, J, 4), translations (T, J, 3), times (T,).
"""

import numpy as np


def normalize(q):
    q = np.asarray(q, dtype=np.float64)
    n = np.linalg.norm(q, axis=-1, keepdims=True)
    return q / np.maximum(n, 1e-12)


def nlerp(q0, q1, f):
    """Normalised linear interpolation of quaternion arrays (..., 4) along the shortest arc."""
    q0, q1 = np.asarray(q0, dtype=np.float64), np.asarray(q1, dtype=np.float64)
    sign = np.where(np.sum(q0 * q1, axis=-1, keepdims=True) < 0.0, -1.0, 1.0)
    return normalize((1.0 - f) * q0 + f * sign * q1)


def remove_root_drift(trans, axis, joint=0):
    """Copy of trans (T, J, 3) with the travel of the root joint along `axis` removed (in-place walk). Returns
    (trans, drift): drift = how far the root travelled along that axis over the cycle (asset units, signed)."""
    out = np.array(trans, dtype=np.float64, copy=True)
    base = out[0, joint, axis]
    drift = float(out[-1, joint, axis] - base)
    out[:, joint, axis] = base
    return out, drift


def pose_at(times, rots, trans, phase):
    """Pose at phase (any real number, wrapped to 0..1) of the cycle: (rots (J, 4), trans (J, 3)). The last sample is
    treated as the end of the cycle (equal to the first up to the root travel)."""
    times = np.asarray(times, dtype=np.float64)
    t0, t1 = float(times[0]), float(times[-1])
    t = t0 + (float(phase) % 1.0) * (t1 - t0)
    k = int(np.searchsorted(times, t, side="right"))
    k = min(max(k, 1), len(times) - 1)
    f = (t - times[k - 1]) / max(float(times[k] - times[k - 1]), 1e-12)
    f = min(max(f, 0.0), 1.0)
    return nlerp(rots[k - 1], rots[k], f), (1.0 - f) * trans[k - 1] + f * trans[k]


def advance_phase(phase, distance, stride):
    """New phase after walking `distance` (same unit as stride = distance per full cycle)."""
    if stride <= 0 or distance != distance:
        return phase % 1.0
    return (phase + max(distance, 0.0) / stride) % 1.0


def idle_pose(rots, trans):
    """Standing pose from a walk cycle: the average over the whole cycle (legs and arms swing symmetrically around it, so
    the average has the feet together and the arms at the sides). rots (T, J, 4) -> (J, 4); trans (T, J, 3) -> (J, 3)."""
    rots = np.asarray(rots, dtype=np.float64)
    ref = rots[0]
    sign = np.where(np.sum(rots * ref, axis=-1, keepdims=True) < 0.0, -1.0, 1.0)     # same hemisphere as sample 0
    return normalize((rots * sign).mean(axis=0)), np.asarray(trans, dtype=np.float64).mean(axis=0)


def blend_pose(rots_a, trans_a, rots_b, trans_b, w):
    """Pose a (w = 0) .. pose b (w = 1)."""
    w = min(max(float(w), 0.0), 1.0)
    return nlerp(rots_a, rots_b, w), (1.0 - w) * np.asarray(trans_a) + w * np.asarray(trans_b)


def phase_gap(a, b):
    """Shortest distance between two phases on the cycle (0..0.5)."""
    d = abs((a - b) % 1.0)
    return min(d, 1.0 - d)

