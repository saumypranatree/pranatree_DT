"""2D boxes of the PEOPLE one CCTV camera sees (SIMULATED detections) - pure numpy, no omni / pxr imports
(tests/test_people_view.py).

A real person detector returns, per person, a rectangle (x, y, w, h) in the IMAGE of one camera. Here the rectangle is computed
from the known positions of the people in the twin, with the same visibility rules as the simulated CCTV chain (cctv_layout /
cctv_sim) - for ONE camera at its approved pose:

  1. RANGE      the feet must be between cctv_layout.MIN_RANGE_M and MAX_RANGE_M (1 .. 18 m) from the camera;
  2. OCCLUSION  straight rays from the camera to the feet and up the body (0.1 m steps, cctv_layout.visible_bottom) are tested
                against the fixtures (data/cctv_occluders.json, real heights): feet visible = whole body; feet hidden but the
                body visible above a fixture = a PARTIAL box that starts at the lowest visible height; lowest visible point
                above HIDDEN_BELOW_M (1.4 m) or head hidden = not detected;
  3. PROJECTION the 4 corners of the person's box (feet left / right at the lowest visible height, head left / right at
                1.7 m, 0.5 m wide, across the line of sight) are projected into the image; the box is their bounding rectangle;
  4. FRAME      a person behind the camera is dropped; a box that sticks out of the image is clipped, and dropped when less than
                MIN_IN_FRAME of it is inside;
  5. PEOPLE     a person more than HIDDEN_BY_PEOPLE covered by NEARER people's boxes is dropped (a detector would miss them).

Image coordinates are fractions of the rendered frame: x / y in 0..1, (0, 0) = top-left (the dashboard draws them over the
video). The projection itself is injected (`project`): the Kit side passes the viewport's matrix, tests and previews pass a
VirtualCamera - so this module needs no Isaac Sim.
Not modelled: motion blur, a person's pose / arms, objects that look like people.
"""

import math

import numpy as np

try:
    from . import cctv_cam, cctv_layout
except ImportError:  # imported as a top-level module (offline scripts / tests)
    import cctv_cam
    import cctv_layout

PERSON_HEIGHT_M = cctv_cam.PERSON_HEIGHT_M          # = dt_man.HEIGHT_M, the height of the figures in the twin
SHOULDER_M = cctv_cam.PERSON_SHOULDER_M
HIDDEN_BELOW_M = 1.4        # lowest visible body point above this = not detected (cctv_sim NoiseConfig.undetectable_visible_bottom_m)
MIN_IN_FRAME = 0.5          # share of the person's box that must be inside the image
MIN_SIDE = 0.01             # boxes narrower / lower than this fraction of the frame are dropped
HIDDEN_BY_PEOPLE = 0.7      # share of a person's box covered by nearer people's boxes above which they are dropped
POSE_TOL_M = 0.05           # the viewport camera must stand this close to the approved camera position ...
POSE_TOL_DEG = 0.5          # ... and look this close to its approved direction


def pose_matches(cam, eye_m, forward, tol_m=POSE_TOL_M, tol_deg=POSE_TOL_DEG):
    """True when a camera at `eye_m` (metres) looking along `forward` is the approved camera `cam` (VirtualCamera): within
    `tol_m` of its position and `tol_deg` of its direction. Navigating inside a CCTV view moves the camera; then it is no
    longer that camera and nothing may be detected through it."""
    e, f = np.asarray(eye_m, float), np.asarray(forward, float)
    n = float(np.linalg.norm(f))
    if n < 1e-9 or float(np.linalg.norm(e - cam.pos)) > tol_m:
        return False
    return float(np.dot(f / n, cam.forward)) >= math.cos(math.radians(tol_deg))


def _area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _inter(a, b):
    return _area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def people_boxes(project, cam, maps, people):
    """The people camera `cam` (VirtualCamera, store frame metres) detects.
    project(points (N, 3) metres) -> (N, 2) image fractions (u right, v DOWN, 0..1), NaN for a point behind the camera;
    maps = cctv_layout.occluder_maps(...) or None (no fixtures); people = [(id, x_m, y_m)].
    -> [{id, x, y, w, h, occ, d}] far to near (draw order); occ = body partly hidden by a fixture, d = distance in metres."""
    if not people:
        return []
    ids = [p[0] for p in people]
    X = np.array([p[1] for p in people], float)
    Y = np.array([p[2] for p in people], float)
    dist = np.asarray(cam.ground_distance(X, Y), float)
    cand = np.nonzero((dist >= cctv_layout.MIN_RANGE_M) & (dist <= cctv_layout.MAX_RANGE_M))[0]
    if not len(cand):
        return []
    hvis = cctv_layout.visible_bottom(cam.pos, X[cand], Y[cand], maps) if maps is not None else np.zeros(len(cand))
    keep = hvis <= HIDDEN_BELOW_M
    cand, hvis = cand[keep], hvis[keep]
    if not len(cand):
        return []
    r = np.asarray(cam.right[:2], float)
    r = r / max(float(np.linalg.norm(r)), 1e-9)               # horizontal, across the line of sight
    hw = 0.5 * SHOULDER_M
    pts = []
    for i, h0 in zip(cand, hvis):
        x, y = X[i], Y[i]
        pts += [(x - hw * r[0], y - hw * r[1], h0), (x + hw * r[0], y + hw * r[1], h0),
                (x + hw * r[0], y + hw * r[1], PERSON_HEIGHT_M), (x - hw * r[0], y - hw * r[1], PERSON_HEIGHT_M)]
    uv = np.asarray(project(np.array(pts, float)), float).reshape(len(cand), 4, 2)
    cands = []                                                # (distance, index into cand, raw box)
    for n, i in enumerate(cand):
        c = uv[n]
        if not np.all(np.isfinite(c)):
            continue                                          # a corner is behind the camera
        raw = (float(c[:, 0].min()), float(c[:, 1].min()), float(c[:, 0].max()), float(c[:, 1].max()))
        cands.append((float(dist[i]), n, raw))
    cands.sort(key=lambda t: t[0])                            # near to far
    out = []
    for k, (d, n, raw) in enumerate(cands):
        a = _area(raw)
        if a <= 0:
            continue
        clipped = (max(0.0, raw[0]), max(0.0, raw[1]), min(1.0, raw[2]), min(1.0, raw[3]))
        if _area(clipped) / a < MIN_IN_FRAME or clipped[2] - clipped[0] < MIN_SIDE or clipped[3] - clipped[1] < MIN_SIDE:
            continue                                          # mostly outside the image / too small
        covered = sum(_inter(raw, other[2]) for other in cands[:k])
        if covered / a > HIDDEN_BY_PEOPLE:
            continue                                          # hidden behind nearer people
        i = int(cand[n])
        out.append({"id": ids[i], "x": round(clipped[0], 4), "y": round(clipped[1], 4),
                    "w": round(clipped[2] - clipped[0], 4), "h": round(clipped[3] - clipped[1], 4),
                    "occ": bool(hvis[n] > 0.0), "d": round(d, 1)})
    out.reverse()                                             # far first: the nearest person is drawn last (on top)
    return out


def virtual_camera_project(cam):
    """project() for a VirtualCamera (tests, previews): pixel / image size, NaN behind the camera."""
    def project(points):
        u, v, d = cam.project(points)
        return np.stack([u / cam.w, v / cam.h], 1)
    return project
