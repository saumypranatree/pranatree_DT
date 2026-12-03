"""Placeholder shopper simulation for the store heatmap. Pure Python + numpy: no omni / pxr imports,
so it runs (and is unit tested) without Isaac Sim.

Coordinates are the two horizontal stage axes (a, b) in stage units; `units_per_m` converts metres.
Customers enter at the entrance, visit a few destinations (shelf aisles, fridges, produce, bakery,
vending), queue at an open checkout, pay and leave through the entrance again. Heat is counted from
where they walk (x1) and stand (x2), so the heatmap only shows floor that simulated people actually use.
"""

import collections
import heapq
import math
import random
import re

import numpy as np

# ------------------------------------------------------------------ tunables (metres / seconds)
NUM_CUSTOMERS = 40            # maximum number of shoppers (with a day target the number in the store varies 0..this)
MIN_SEPARATION_M = 0.6         # shoppers keep at least this distance from each other (bodies do not overlap / walk through)
SEPARATION_RATE = 8.0         # fraction of the overlap removed per second (soft push, no jitter)
OFFSET_DECAY_S = 2.0          # a draw offset fades back to the real path with this time constant
MAX_OFFSET_M = 0.7            # ... and is never larger than this
ENTRY_SMOOTH_S = 12.0         # day target: closing a gap between the target and the shoppers inside takes about this long
DRAIN_S = 15.0                # ... and sending surplus shoppers to the exit about this long
CELL_M = 0.5                  # heatmap / walking grid cell size
FIXTURE_PAD_M = 0.15          # clearance kept around fixtures and obstacles
ACCESS_REACH_M = 1.2          # floor within this distance of a fixture counts as "at" the fixture
WALK_SPEED_MPS = {"cart": 0.8, "basket": 1.0}   # real walking pace (pushing a cart is slower)
ACCEL_MPS2 = 0.5              # speeding up / slowing down: customers ease in and stop gently
MIN_SPEED_MPS = 0.15          # never slower than this while walking (always arrives)
TURN_RATE_DPS = 180.0         # how fast a customer turns to face the walking direction
SHARP_TURN_DEG = 70.0         # turning more than this -> slow down while turning
PATH_CLEARANCE_M = 0.2        # straightened paths keep this distance from blocked floor
BASKET_SHARE = 0.4            # share of customers with a basket instead of a cart
STOPS_PER_TRIP = (3, 8)       # destinations visited before going to the checkout
DWELL_S = {"aisle": (10.0, 45.0), "fridge": (8.0, 25.0), "produce": (10.0, 35.0),
           "bakery": (40.0, 120.0), "vending": (10.0, 25.0)}
FULL_LANE_WAIT_S = (4.0, 8.0)   # all checkout lanes full: wait this long, then try again
PAY_S = (15.0, 45.0)           # 3 open lanes keep up with 30 customers, with short queues at busy times
BUY_PROBABILITY = 0.55
ZONE_WEIGHTS = {"aisle": 0.45, "fridge": 0.20, "produce": 0.15, "bakery": 0.12, "vending": 0.05}
# Short memory so the floor heat looks LIVE: heat builds under shoppers and fades once they leave.
# Half-life in simulated seconds: a cell keeps ~25 % of its heat after 3 min and ~6 % after 6 min.
# (Was 1800 = a 30-minute average, which barely moves on screen.) 120 is the fallback if 90 flickers.
HEAT_HALF_LIFE_S = 90
# The colour scale (97th percentile of the heat) is smoothed across redraws: with a short memory the raw
# percentile jumps whenever a few shoppers enter or leave, and the whole floor would "pump" brighter / darker.
HEAT_REF_KEEP = 0.8           # new ref = 0.8 x previous + 0.2 x current (see heat_image prev_ref)
SEED = 7
# Aisle ranking (top aisles, #1/#2/#3 badges, Store Insights, dashboard): score = w_footfall * footfall_norm +
# w_sales * sales_norm, each normalised 0..1 across the aisles (value / best aisle's value). Setting aisle_rank_weights.
AISLE_RANK_WEIGHTS = (0.5, 0.5)   # (footfall = visits of the aisle, sales = units sold of the aisle's items)

# checkout geometry: customers pay standing in the lane on the + side of the counter's short axis,
# and queue behind each other along the long axis, away from the entrance (into the store)
LANE_OFFSET_M = 0.45
LANE_HALF_WIDTH_M = 0.25
QUEUE_START_M = 0.6
QUEUE_SPACING_M = 1.2
MAX_QUEUE_SLOTS = 5

ZONE_OF_KIND = {"shelf": "aisle", "wall_fridge": "fridge", "fridge": "fridge", "meat_fridge": "fridge",
                "produce": "produce", "bakery": "bakery", "vending": "vending"}
ZONE_TITLES = {"aisle": "Shelf aisles", "fridge": "Fridges", "produce": "Produce", "bakery": "Bakery",
               "vending": "Vending", "checkout": "Checkout"}
_SHELF_RE = re.compile(r"SM_Shelf_(\d+)([A-Za-z]*)$")


def _wrap(a):
    """Angle -> (-pi, pi]."""
    return (a + math.pi) % (2.0 * math.pi) - math.pi


def _angle_diff(a, b):
    """Signed smallest rotation from b to a."""
    return _wrap(a - b)


def _pretty(name):
    return name[3:] if name.startswith("SM_") else name


# ------------------------------------------------------------------ store description
class Fixture:
    """One store fixture from the data file: prim name, data 'type', floor rectangle (min_a, min_b, max_a, max_b)."""

    def __init__(self, name, kind, rect, items=(), status=None):
        self.name = name
        self.kind = kind
        self.rect = tuple(float(v) for v in rect)
        self.items = list(items)
        self.status = status


class Destination:
    """A place customers walk to and stop at: a shelf aisle (shelves grouped by number) or one fixture."""

    def __init__(self, name, zone, fixtures, rect, items):
        self.name = name
        self.zone = zone
        self.fixtures = fixtures            # prim names
        self.rect = rect
        self.items = items
        self.cells = []                     # walkable (i, j) cells where customers stand
        self.popularity = 1.0
        self.visits = 0
        self.sales_units = 0                # units sold of this destination's items (aisle ranking)
        self.center = ((rect[0] + rect[2]) / 2.0, (rect[1] + rect[3]) / 2.0)


class Checkout:
    """A checkout counter with a pay spot in its lane and queue slots behind it."""

    def __init__(self, fixture, entrance, units_per_m):
        u = units_per_m
        r = fixture.rect
        self.name = fixture.name
        m = re.search(r"(\d+)$", fixture.name)
        self.label = f"Checkout {int(m.group(1))}" if m else _pretty(fixture.name)
        self.is_open = str(fixture.status or "OPEN").upper() == "OPEN"
        lo, hi = (r[0], r[1]), (r[2], r[3])
        center = ((r[0] + r[2]) / 2.0, (r[1] + r[3]) / 2.0)
        L = 0 if (r[2] - r[0]) > (r[3] - r[1]) else 1   # long axis
        S = 1 - L

        def pt(l, s):
            p = [0.0, 0.0]
            p[L], p[S] = l, s
            return tuple(p)

        lane = hi[S] + LANE_OFFSET_M * u
        sign = 1.0 if entrance is None or entrance[L] < center[L] else -1.0
        far = hi[L] if sign > 0 else lo[L]
        self.pay_point = pt(center[L], lane)
        self.slot_points = [self.pay_point] + [
            pt(far + sign * (QUEUE_START_M + k * QUEUE_SPACING_M) * u, lane) for k in range(MAX_QUEUE_SLOTS - 1)
        ]
        c0, c1 = pt(lo[L] - 1.0 * u, lane - LANE_HALF_WIDTH_M * u), pt(hi[L] + 1.0 * u, lane + LANE_HALF_WIDTH_M * u)
        self.carve_rect = (min(c0[0], c1[0]), min(c0[1], c1[1]), max(c0[0], c1[0]), max(c0[1], c1[1]))
        self.pay_cell = None
        self.slot_cells = []
        self.queue = []                     # customers, head first
        self.served = 0
        self.wait_sum = 0.0

    @property
    def usable(self):
        return self.is_open and self.pay_cell is not None

    def avg_wait(self):
        return self.wait_sum / self.served if self.served else 0.0


# ------------------------------------------------------------------ walkable grid
class StoreGrid:
    """Walkable floor grid. Blocked: fixtures, obstacles, building walls. Optionally limited to the building
    floor and to customer-area rectangles; checkout lanes are carved open."""

    def __init__(self, blocked_rects, bounds, units_per_m, floor_pts=None, wall_pts=None,
                 area_rects=None, entrance=None, carve_rects=()):
        self.u = units_per_m
        self.cell = CELL_M * units_per_m
        self.b = tuple(float(v) for v in bounds)  # (min_a, min_b, max_a, max_b)
        self.nx = max(2, int(math.ceil((self.b[2] - self.b[0]) / self.cell)))
        self.ny = max(2, int(math.ceil((self.b[3] - self.b[1]) / self.cell)))
        pad = FIXTURE_PAD_M * units_per_m

        ca = self.b[0] + (np.arange(self.nx) + 0.5) * self.cell
        cb = self.b[1] + (np.arange(self.ny) + 0.5) * self.cell
        self.ga, self.gb = np.meshgrid(ca, cb, indexing="ij")
        blocked = np.zeros((self.nx, self.ny), dtype=bool)
        solid = np.zeros_like(blocked)          # fixture footprints without padding (never carved)
        for r in blocked_rects:
            blocked |= self._in_rect(r, pad)
            solid |= self._in_rect(r, 0.0)
        if wall_pts is not None and len(wall_pts):
            walls = self._rasterize(wall_pts)
            blocked |= walls
            solid |= walls
        self.floor_found = False
        if floor_pts is not None and len(floor_pts):
            floor_mask = self._rasterize(floor_pts)
            if floor_mask.mean() > 0.2:  # building floor really lies under this area
                blocked |= ~floor_mask
                self.floor_found = True
        area = np.ones_like(blocked)
        if area_rects:
            area = np.zeros_like(blocked)
            for r in area_rects:
                area |= self._in_rect(r, 0.0)
        walk = ~blocked & area
        for r in carve_rects:
            walk |= self._in_rect(r, 0.0) & ~solid & area
        self.walkable = self._component(walk, entrance)
        self.walkable_area_m2 = float(self.walkable.sum()) * CELL_M * CELL_M

        cells = np.argwhere(self.walkable)
        if entrance is not None:
            d2 = (self.ga - entrance[0]) ** 2 + (self.gb - entrance[1]) ** 2
            near = self.walkable & (d2 <= (1.5 * units_per_m) ** 2)
            spawn = np.argwhere(near)
            if not len(spawn):  # entrance point outside the floor: nearest walkable cell
                k = np.argmin(np.where(self.walkable, d2, np.inf))
                spawn = np.array([np.unravel_index(k, d2.shape)])
        else:
            edge = np.zeros_like(self.walkable)
            edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = True
            spawn = np.argwhere(edge & self.walkable)
        if not len(spawn):
            spawn = cells
        self.entrance_cells = [(int(i), int(j)) for i, j in spawn]

    def _in_rect(self, r, pad):
        return (self.ga >= r[0] - pad) & (self.ga <= r[2] + pad) & (self.gb >= r[1] - pad) & (self.gb <= r[3] + pad)

    def _rasterize(self, pts):
        pts = np.asarray(pts, dtype=np.float64)
        i = np.floor((pts[:, 0] - self.b[0]) / self.cell).astype(int)
        j = np.floor((pts[:, 1] - self.b[1]) / self.cell).astype(int)
        ok = (i >= 0) & (i < self.nx) & (j >= 0) & (j < self.ny)
        mask = np.zeros((self.nx, self.ny), dtype=bool)
        mask[i[ok], j[ok]] = True
        return mask

    def _component(self, walk, entrance):
        """Connected walkable area: the one containing the entrance, else the largest."""
        nx, ny = walk.shape
        label = np.zeros(walk.shape, dtype=np.int32)
        sizes = [0]
        for i in range(nx):
            for j in range(ny):
                if walk[i, j] and not label[i, j]:
                    cur = len(sizes)
                    size = 0
                    dq = collections.deque([(i, j)])
                    label[i, j] = cur
                    while dq:
                        a, b = dq.popleft()
                        size += 1
                        for da, db in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                            p, q = a + da, b + db
                            if 0 <= p < nx and 0 <= q < ny and walk[p, q] and not label[p, q]:
                                label[p, q] = cur
                                dq.append((p, q))
                    sizes.append(size)
        if len(sizes) == 1:
            return walk
        keep = int(np.argmax(sizes))
        if entrance is not None:
            d2 = (self.ga - entrance[0]) ** 2 + (self.gb - entrance[1]) ** 2
            k = np.argmin(np.where(walk, d2, np.inf))
            near = label[np.unravel_index(k, d2.shape)]
            if near and sizes[near] >= 0.1 * max(sizes):  # ignore a tiny pocket right at the door
                keep = int(near)
        return label == keep

    def center_of(self, i, j):
        return (self.b[0] + (i + 0.5) * self.cell, self.b[1] + (j + 0.5) * self.cell)

    def cell_of(self, pa, pb):
        i = int((pa - self.b[0]) / self.cell)
        j = int((pb - self.b[1]) / self.cell)
        return min(max(i, 0), self.nx - 1), min(max(j, 0), self.ny - 1)

    def cells_near(self, rect, reach):
        inside = (self.ga >= rect[0] - reach) & (self.ga <= rect[2] + reach) & \
                 (self.gb >= rect[1] - reach) & (self.gb <= rect[3] + reach) & self.walkable
        return [(int(i), int(j)) for i, j in np.argwhere(inside)]

    def walkable_at(self, pa, pb):
        i = int((pa - self.b[0]) / self.cell)
        j = int((pb - self.b[1]) / self.cell)
        return 0 <= i < self.nx and 0 <= j < self.ny and bool(self.walkable[i, j])

    def line_clear(self, p, q, clearance):
        """True if the straight line p -> q stays on walkable floor, with `clearance` on both sides
        (centre line + two side lines sampled every half cell, checked in one numpy operation)."""
        da, db = q[0] - p[0], q[1] - p[1]
        d = math.hypot(da, db)
        if d < 1e-9:
            return self.walkable_at(*p)
        na, nb = -db / d * clearance, da / d * clearance   # sideways offset
        f = np.linspace(0.0, 1.0, max(2, int(d / (self.cell * 0.5)) + 2))
        a = p[0] + da * f
        b = p[1] + db * f
        a = np.concatenate((a, a + na, a - na))
        b = np.concatenate((b, b + nb, b - nb))
        i = np.floor((a - self.b[0]) / self.cell).astype(int)
        j = np.floor((b - self.b[1]) / self.cell).astype(int)
        if i.min() < 0 or j.min() < 0 or i.max() >= self.nx or j.max() >= self.ny:
            return False
        return bool(self.walkable[i, j].all())

    def straighten(self, start, points, clearance):
        """String pulling: drop waypoints that can be skipped with a clear straight line, so customers walk
        diagonally across open floor instead of in grid zig-zags. One forward pass (linear in path length)."""
        out, cur = [], start
        for k in range(len(points) - 1):
            if not self.line_clear(cur, points[k + 1], clearance):   # can't see past point k -> keep it
                out.append(points[k])
                cur = points[k]
        if points:
            out.append(points[-1])
        return out

    def path(self, start, goal):
        """Shortest 4-connected path on walkable cells (A* with Manhattan distance - same result as a
        breadth-first search, far fewer cells explored). Returns cells without start, or None."""
        if start == goal:
            return []
        w = getattr(self, "_walk_rows", None)
        if w is None or len(w) != self.nx:
            w = self._walk_rows = self.walkable.tolist()   # plain lists: much faster to index than numpy
        if not w[goal[0]][goal[1]]:
            return None
        gi, gj = goal
        prev = {start: None}
        cost = {start: 0}
        heap = [(abs(start[0] - gi) + abs(start[1] - gj), 0, start)]
        while heap:
            _, g, cur = heapq.heappop(heap)
            if cur == goal:
                out = [cur]
                while prev[out[-1]] != start:
                    out.append(prev[out[-1]])
                return out[::-1]
            if g > cost[cur]:
                continue
            a, b = cur
            for n in ((a + 1, b), (a - 1, b), (a, b + 1), (a, b - 1)):
                if 0 <= n[0] < self.nx and 0 <= n[1] < self.ny and w[n[0]][n[1]] and g + 1 < cost.get(n, 1 << 30):
                    cost[n] = g + 1
                    prev[n] = cur
                    heapq.heappush(heap, (g + 1 + abs(n[0] - gi) + abs(n[1] - gj), g + 1, n))
        return None


def build_store(fixtures, obstacles, bounds, units_per_m, floor_pts=None, wall_pts=None,
                area_rects=None, entrance=None):
    """Fixtures + building samples -> (StoreGrid, destinations, checkouts)."""
    checkouts = [Checkout(f, entrance, units_per_m) for f in fixtures if f.kind == "checkout"]
    grid = StoreGrid([f.rect for f in fixtures] + list(obstacles), bounds, units_per_m, floor_pts, wall_pts,
                     area_rects, entrance, [c.carve_rect for c in checkouts if c.is_open])
    for c in checkouts:
        c.pay_cell, c.slot_cells = None, []
        for k, p in enumerate(c.slot_points):
            cell = grid.cell_of(*p)
            if not grid.walkable[cell]:
                break
            if k == 0:
                c.pay_cell = cell
            c.slot_cells.append(cell)

    # destinations: shelves grouped into aisles by number (SM_Shelf_3A + SM_Shelf_3B -> Aisle 3), others one each
    groups = collections.OrderedDict()
    for f in fixtures:
        zone = ZONE_OF_KIND.get(f.kind)
        if zone is None:
            continue
        m = _SHELF_RE.search(f.name) if f.kind == "shelf" else None
        key = ("aisle", int(m.group(1))) if m else (zone, f.name)
        groups.setdefault(key, []).append(f)
    reach = ACCESS_REACH_M * units_per_m
    destinations = []
    for key, members in sorted(groups.items(), key=lambda kv: (kv[0][0], str(kv[0][1]).zfill(6))):
        rect = (min(f.rect[0] for f in members), min(f.rect[1] for f in members),
                max(f.rect[2] for f in members), max(f.rect[3] for f in members))
        items = []
        for f in members:
            items += [it for it in f.items if it not in items]
        name = f"Aisle {key[1]}" if key[0] == "aisle" and isinstance(key[1], int) else _pretty(members[0].name)
        zone = key[0] if key[0] == "aisle" else ZONE_OF_KIND[members[0].kind]
        d = Destination(name, zone, [f.name for f in members], rect, items)
        d.cells = grid.cells_near(rect, reach)
        if d.cells:
            destinations.append(d)
    return grid, destinations, checkouts


# ------------------------------------------------------------------ customers
class Customer:
    def __init__(self, cid, kind, pos, entered_at):
        self.id = cid
        self.kind = kind            # "cart" | "basket"
        self.pos = pos              # (a, b) stage units
        self.waypoints = []
        self.state = "walk"         # walk -> dwell ... -> queue -> pay -> exit
        self.plan = []              # destinations still to visit
        self.target = None          # destination being walked to
        self.dwell_left = 0.0
        self.entered_at = entered_at
        self.checkout = None
        self.slot = None            # queue cell currently walked to / stood on
        self.queued_at = 0.0
        self.speed = 0.0            # current walking speed, stage units / s
        self.heading = 0.0          # facing direction, radians (0 = +a axis, counter-clockwise)
        self.off = (0.0, 0.0)       # collision-avoidance draw offset, stage units (ShopSim._separate / draw_pos)


class ShopSim:
    def __init__(self, grid, destinations, checkouts, num_customers=NUM_CUSTOMERS, seed=SEED, zone_weights=None):
        self.g = grid
        self.destinations = destinations
        for d in destinations:          # layouts can be reused: start from a clean state
            d.visits = 0
            d.sales_units = 0
        for co in checkouts:
            co.queue, co.served, co.wait_sum = [], 0, 0.0
        self.checkouts = [c for c in checkouts if c.usable]
        self.all_checkouts = checkouts
        self.rng = random.Random(seed)
        self.heat = np.zeros((grid.nx, grid.ny), dtype=np.float64)
        self.sales = collections.Counter()
        self.zone_visits = collections.Counter()
        self.total_visits = 0
        self.dwell_sum = 0.0
        self.dwell_count = 0
        self.trip_sum = 0.0
        self.trip_count = 0
        self.sim_time = 0.0
        weights = dict(ZONE_WEIGHTS, **(zone_weights or {}))
        self.zones = {}
        for d in destinations:
            self.zones.setdefault(d.zone, []).append(d)
        self.zone_list = sorted(self.zones)
        self.zone_weight = [max(0.0, float(weights.get(z, 0.05))) for z in self.zone_list]
        self.item_weight = {}
        for d in destinations:
            d.popularity = self.rng.uniform(0.25, 1.0) ** 1.5
            for it in d.items:
                self.item_weight.setdefault(it, self.rng.uniform(0.2, 1.0) ** 2)
        self._walk_cells = [(int(i), int(j)) for i, j in np.argwhere(grid.walkable)]
        self._next_id = 0
        self.max_customers = int(num_customers)
        self.target = None            # None = fixed crowd (old behaviour); a number = day target, see set_target
        self.heat_half_life_s = HEAT_HALF_LIFE_S
        self._spawn_acc = 0.0
        self.customers = [self._new_customer(anywhere=True) for _ in range(num_customers)]

    # ---------------------------------------------------------------- planning
    def _jitter(self, p):
        j = self.g.cell * 0.3
        return (p[0] + self.rng.uniform(-j, j), p[1] + self.rng.uniform(-j, j))

    def _sample_plan(self, n):
        plan = []
        if not self.zone_list or sum(self.zone_weight) <= 0:
            return plan
        for _ in range(n * 3):
            if len(plan) >= n:
                break
            zone = self.rng.choices(self.zone_list, weights=self.zone_weight)[0]
            options = [d for d in self.zones[zone] if d not in plan]
            if options:
                plan.append(self.rng.choices(options, weights=[d.popularity for d in options])[0])
        return plan

    def _new_customer(self, anywhere=False):
        self._next_id += 1
        kind = "basket" if self.rng.random() < BASKET_SHARE else "cart"
        if anywhere:  # initial population: already somewhere in the store, part-way through the trip
            cell = self.rng.choice(self._walk_cells)
            entered = self.sim_time - self.rng.uniform(0.0, 600.0)
            plan = self._sample_plan(self.rng.randint(1, STOPS_PER_TRIP[1]))
        else:
            cell = self.rng.choice(self.g.entrance_cells)
            entered = self.sim_time
            plan = self._sample_plan(self.rng.randint(*STOPS_PER_TRIP))
        c = Customer(self._next_id, kind, self._jitter(self.g.center_of(*cell)), entered)
        c.plan = plan
        self._next(c)
        if c.waypoints:
            c.heading = math.atan2(c.waypoints[0][1] - c.pos[1], c.waypoints[0][0] - c.pos[0])
        else:
            c.heading = self.rng.uniform(-math.pi, math.pi)
        return c

    def _route(self, c, goal):
        route = self.g.path(self.g.cell_of(*c.pos), goal)
        if route is None:
            return False
        if not route:
            c.waypoints = []
            return True
        points = [self.g.center_of(*cell) for cell in route]
        end = self._jitter(points[-1])
        if self.g.walkable_at(*end):
            points[-1] = end
        c.waypoints = self.g.straighten(c.pos, points, PATH_CLEARANCE_M * self.g.u)
        return True

    def _next(self, c):
        """Walk to the next destination, else to a checkout queue, else out."""
        while c.plan:
            d = c.plan.pop(0)
            if self._route(c, self.rng.choice(d.cells)):
                c.state, c.target = "walk", d
                return
        if c.checkout is None and self.checkouts:
            for co in sorted(self.checkouts, key=lambda co: (len(co.queue), self.rng.random())):
                if len(co.queue) >= len(co.slot_cells):          # lane full: nobody stacks on the last slot
                    continue
                slot = co.slot_cells[len(co.queue)]
                if self._route(c, slot):
                    co.queue.append(c)
                    c.state, c.target, c.checkout, c.slot, c.queued_at = "queue", None, co, slot, self.sim_time
                    return
            if any(len(co.queue) >= len(co.slot_cells) for co in self.checkouts):
                c.state, c.target, c.waypoints = "dwell", None, []      # every lane is full: wait a few seconds, try again
                c.dwell_left = self.rng.uniform(*FULL_LANE_WAIT_S)
                return
        self._leave(c)

    def _leave(self, c):
        c.state, c.target, c.checkout = "exit", None, None
        if not self._route(c, self.rng.choice(self.g.entrance_cells)):
            c.waypoints = []

    def _queue_slot(self, c):
        co = c.checkout
        return co.slot_cells[min(co.queue.index(c), len(co.slot_cells) - 1)]

    # ---------------------------------------------------------------- simulation step
    def step(self, dt):
        self.sim_time += dt
        self.heat *= math.exp(-math.log(2.0) * dt / self.heat_half_life_s)
        gone = []
        for idx, c in enumerate(self.customers):
            cell = self.g.cell_of(*c.pos)
            if c.state == "dwell":
                c.dwell_left -= dt
                self.heat[cell] += dt * 2.0  # standing still counts more than walking past
                if c.dwell_left <= 0.0:
                    self._next(c)
                continue
            if c.state == "pay":
                c.dwell_left -= dt
                self.heat[cell] += dt * 2.0
                if c.dwell_left <= 0.0:
                    co = c.checkout
                    co.queue.remove(c)
                    co.served += 1
                    self._leave(c)
                continue
            if c.state == "queue":
                slot = self._queue_slot(c)
                if slot != c.slot:            # the line moved up
                    c.slot = slot
                    self._route(c, slot)
                if not c.waypoints:
                    self.heat[cell] += dt * 2.0
                    co = c.checkout
                    if co.queue[0] is c and slot == co.pay_cell:
                        co.wait_sum += self.sim_time - c.queued_at
                        self.zone_visits["checkout"] += 1
                        c.state, c.dwell_left = "pay", self.rng.uniform(*PAY_S)
                    continue
            self.heat[cell] += dt
            if not c.waypoints:
                if c.state == "exit":
                    self.trip_sum += self.sim_time - c.entered_at
                    self.trip_count += 1
                    if self.target is not None and len(self.customers) - len(gone) > self.target:
                        gone.append(c)          # the store should be emptier: this shopper just leaves
                    else:
                        self.customers[idx] = self._new_customer()
                elif c.target is not None:
                    self._arrive(c)
                else:
                    self._next(c)
                continue
            self._move(c, dt)
        if gone:
            ids = {c.id for c in gone}
            self.customers = [c for c in self.customers if c.id not in ids]
        if self.target is not None:
            self._follow_target(dt)
        if len(self.customers) > 1:
            self._separate(dt)

    def _separate(self, dt):
        """Soft collision avoidance for what is DRAWN: every shopper has a small draw offset (c.off, stage units) that
        pushes two shoppers closer than MIN_SEPARATION_M apart along the line between them (a standing shopper is not
        pushed, a pushed one never ends in a blocked cell) and fades back to zero when nobody is close. The simulation
        itself (path following, speed limits, heat, queues, CCTV chain) keeps using c.pos, so nothing else changes:
        the viewport shows people walking AROUND each other instead of through each other (use draw_pos(c))."""
        cs = self.customers
        decay = math.exp(-dt / OFFSET_DECAY_S)
        for c in cs:
            c.off = (c.off[0] * decay, c.off[1] * decay)
        if len(cs) < 2:
            return
        P = np.array([(c.pos[0] + c.off[0], c.pos[1] + c.off[1]) for c in cs], dtype=np.float64)
        sep = MIN_SEPARATION_M * self.g.u
        diff = P[:, None, :] - P[None, :, :]
        dist = np.sqrt((diff ** 2).sum(axis=2))
        np.fill_diagonal(dist, np.inf)
        ii, jj = np.where(np.triu(dist < sep, 1))
        if len(ii) == 0:
            return
        k = min(1.0, SEPARATION_RATE * dt)
        push = np.zeros_like(P)
        still = [c.state in ("pay", "queue") and not c.waypoints for c in cs]
        for i, j in zip(ii, jj):
            d = dist[i, j]
            direction = diff[i, j] / d if d > 1e-6 else np.array([math.cos(i * 2.399), math.sin(i * 2.399)])
            move = (sep - d) * k
            wi, wj = (0.0 if still[i] else 1.0), (0.0 if still[j] else 1.0)
            if wi + wj == 0.0:
                continue
            push[i] += direction * move * wi / (wi + wj)
            push[j] -= direction * move * wj / (wi + wj)
        walk, limit = self.g.walkable, MAX_OFFSET_M * self.g.u
        for idx in np.nonzero(np.abs(push).sum(axis=1) > 0)[0]:
            c = cs[idx]
            off = (c.off[0] + push[idx][0], c.off[1] + push[idx][1])
            n = math.hypot(*off)
            if n > limit:
                off = (off[0] * limit / n, off[1] * limit / n)
            cell = self.g.cell_of(c.pos[0] + off[0], c.pos[1] + off[1])
            if 0 <= cell[0] < walk.shape[0] and 0 <= cell[1] < walk.shape[1] and walk[cell]:
                c.off = off

    def draw_pos(self, c):
        """Where to DRAW a shopper: the simulated position plus the collision-avoidance offset. If that spot is not walkable
        any more (the path moved on while the offset faded) the offset is shrunk until it is."""
        off = c.off
        for _ in range(3):
            p = (c.pos[0] + off[0], c.pos[1] + off[1])
            cell = self.g.cell_of(*p)
            if off == (0.0, 0.0) or (0 <= cell[0] < self.g.walkable.shape[0] and 0 <= cell[1] < self.g.walkable.shape[1]
                                     and self.g.walkable[cell]):
                c.off = off
                return p
            off = (off[0] * 0.5, off[1] * 0.5)
        c.off = (0.0, 0.0)
        return c.pos

    # ---------------------------------------------------------------- day target (number of shoppers in the store)
    def set_target(self, n):
        """Shoppers wanted in the store (0..max_customers), or None for the old fixed crowd. Shoppers enter at the door
        / are sent to the exit gradually (ENTRY_SMOOTH_S, DRAIN_S)."""
        self.target = None if n is None else max(0, min(int(n), self.max_customers))

    def _follow_target(self, dt):
        n = len(self.customers)
        if n < self.target:
            self._spawn_acc += dt * (self.target - n) / ENTRY_SMOOTH_S
            while self._spawn_acc >= 1.0 and len(self.customers) < self.target:
                self.customers.append(self._new_customer())
                self._spawn_acc -= 1.0
        else:
            self._spawn_acc = 0.0
            leaving = sum(1 for c in self.customers if c.state == "exit")
            over = n - self.target - leaving
            if over > 0:
                for c in self.customers:
                    if over <= 0:
                        break
                    if c.state in ("walk", "dwell") and c.checkout is None and self.rng.random() < dt * over / DRAIN_S:
                        self._leave(c)
                        over -= 1

    def apply_target_now(self, n):
        """Jump: the store holds exactly n shoppers right now (used when the time of day is set by hand)."""
        self.set_target(n)
        while len(self.customers) > self.target:
            c = self.customers.pop(self.rng.randrange(len(self.customers)))
            if c.checkout is not None and c in c.checkout.queue:
                c.checkout.queue.remove(c)
        while len(self.customers) < self.target:
            self.customers.append(self._new_customer(anywhere=True))
        self._spawn_acc = 0.0

    def _move(self, c, dt):
        """Walk along the waypoints: ease in, slow down before the last waypoint and in sharp turns,
        turn smoothly (heading is what the viewport shows; the position follows the path exactly)."""
        if not c.waypoints:
            c.speed = 0.0
            return
        u = self.g.u
        ta, tb = c.waypoints[0]
        want = math.atan2(tb - c.pos[1], ta - c.pos[0])
        turn = _angle_diff(want, c.heading)
        remaining = math.hypot(ta - c.pos[0], tb - c.pos[1])
        prev = c.waypoints[0]
        for w in c.waypoints[1:]:
            remaining += math.hypot(w[0] - prev[0], w[1] - prev[1])
            prev = w
        target = min(WALK_SPEED_MPS[c.kind] * u, math.sqrt(2.0 * ACCEL_MPS2 * u * remaining))
        if abs(math.degrees(turn)) > SHARP_TURN_DEG:
            target *= 0.35
        target = max(target, MIN_SPEED_MPS * u)
        step = ACCEL_MPS2 * u * dt
        c.speed = min(max(target, c.speed - 2.0 * step), c.speed + step)
        c.heading = _wrap(c.heading + max(-1.0, min(1.0, turn / max(math.radians(TURN_RATE_DPS) * dt, 1e-9)))
                          * math.radians(TURN_RATE_DPS) * dt)
        dist = c.speed * dt
        while dist > 0 and c.waypoints:
            ta, tb = c.waypoints[0]
            da, db = ta - c.pos[0], tb - c.pos[1]
            d = math.hypot(da, db)
            if d <= dist:
                c.pos = (ta, tb)
                c.waypoints.pop(0)
                dist -= d
            else:
                c.pos = (c.pos[0] + da / d * dist, c.pos[1] + db / d * dist)
                dist = 0
        if not c.waypoints:
            c.speed = 0.0

    def _arrive(self, c):
        d = c.target
        d.visits += 1
        self.total_visits += 1
        self.zone_visits[d.zone] += 1
        dwell = self.rng.uniform(*DWELL_S.get(d.zone, (5.0, 15.0)))
        c.state, c.dwell_left, c.target = "dwell", dwell, None
        self.dwell_sum += dwell
        self.dwell_count += 1
        if d.items and self.rng.random() < BUY_PROBABILITY:
            item = self.rng.choices(d.items, weights=[self.item_weight[i] for i in d.items])[0]
            units = self.rng.randint(1, 3)
            self.sales[item] += units
            d.sales_units += units

    def prewarm(self, seconds, dt=1.0):
        for _ in range(int(seconds / dt)):
            self.step(dt)

    # ---------------------------------------------------------------- results
    def heat_normalized(self):
        """Blurred, 0..1 heat per cell (0 on blocked cells)."""
        h = self.heat
        k = np.array([1.0, 4.0, 6.0, 4.0, 1.0]) / 16.0
        p = np.pad(h, ((2, 2), (0, 0)), mode="edge")
        h = sum(k[i] * p[i:i + h.shape[0], :] for i in range(5))
        p = np.pad(h, ((0, 0), (2, 2)), mode="edge")
        h = sum(k[i] * p[:, i:i + h.shape[1]] for i in range(5))
        h = np.where(self.g.walkable, h, 0.0)
        vals = h[self.g.walkable]
        ref = np.percentile(vals[vals > 0], 97) if np.any(vals > 0) else 1.0
        return np.clip(h / max(ref, 1e-9), 0.0, 1.0)

    def aisle_scores(self, weights=None):
        """Aisle ranking with both components: list of AisleScore, best first (see rank_aisles)."""
        return rank_aisles([d for d in self.destinations if d.zone == "aisle"], weights)

    def top_aisles(self, n=None, weights=None):
        """Aisles best first by the footfall + sales score (AISLE_RANK_WEIGHTS)."""
        ranked = [s.dest for s in self.aisle_scores(weights)]
        return ranked if n is None else ranked[:n]

    def visits_per_hour(self, dest):
        return dest.visits / max(self.sim_time / 3600.0, 1e-6)

    def kinds(self):
        return collections.Counter(c.kind for c in self.customers)

    def avg_trip_s(self):
        return self.trip_sum / self.trip_count if self.trip_count else 0.0


# ------------------------------------------------------------------ aisle ranking (footfall + sales)
class AisleScore:
    """One ranked aisle: its destination, raw visits / units sold, both 0..1 components and the score."""
    __slots__ = ("dest", "visits", "sales_units", "footfall_norm", "sales_norm", "score")

    def __init__(self, dest, visits, sales_units, footfall_norm, sales_norm, score):
        self.dest, self.visits, self.sales_units = dest, visits, sales_units
        self.footfall_norm, self.sales_norm, self.score = footfall_norm, sales_norm, score


def parse_rank_weights(value, default=(0.5, 0.5)):
    """Setting aisle_rank_weights ([footfall, sales] list or "0.5,0.5" text) -> (w_footfall, w_sales).
    Anything else (missing, wrong length, negative, both 0) -> default."""
    try:
        if isinstance(value, str):
            value = value.split(",")
        wf, ws = (float(v) for v in value)
    except (TypeError, ValueError):
        return tuple(default)
    if not (math.isfinite(wf) and math.isfinite(ws)) or wf < 0 or ws < 0 or wf + ws <= 0:
        return tuple(default)
    return wf, ws


def rank_aisles(aisles, weights=None):
    """score = w_footfall * visits / max visits + w_sales * sales_units / max sales_units (0 when nobody visited /
    bought anything); best first, ties -> more visits, then more units, then the given order. weights defaults to
    AISLE_RANK_WEIGHTS; negative weights count as 0."""
    wf, ws = (max(0.0, float(w)) for w in (weights or AISLE_RANK_WEIGHTS))
    aisles = list(aisles)
    max_v = max((a.visits for a in aisles), default=0)
    max_s = max((a.sales_units for a in aisles), default=0)
    out = []
    for a in aisles:
        fn = a.visits / max_v if max_v > 0 else 0.0
        sn = a.sales_units / max_s if max_s > 0 else 0.0
        out.append(AisleScore(a, a.visits, a.sales_units, fn, sn, wf * fn + ws * sn))
    out.sort(key=lambda s: (-round(s.score, 9), -s.visits, -s.sales_units))   # stable: given order on ties
    return out


# ------------------------------------------------------------------ smooth heat image
# Colour scale (classic retail heatmap): blue -> cyan -> green -> yellow -> red
HEAT_STOPS = [(0.00, (0.10, 0.30, 1.00)), (0.25, (0.00, 0.85, 1.00)), (0.50, (0.20, 0.90, 0.25)),
              (0.75, (1.00, 0.90, 0.10)), (1.00, (1.00, 0.15, 0.10))]
HEAT_BLUR_M = 1.0             # softness of the heat blobs (gaussian sigma)
HEAT_EDGE_M = 0.2             # soft edge where the customer floor meets fixtures / walls
HEAT_FADE = (0.03, 0.40)      # opacity ramps up between these heat levels -> quiet floor fades to nothing
HEAT_MAX_ALPHA = 0.75
HEAT_FLOOR_TINT = (1.0, 1.0, 1.0)  # whole customer floor gets this very faint tint, so the heatmap visibly
HEAT_FLOOR_ALPHA = 0.14            # covers the store even where nobody walks (0 = off)
HEAT_IMAGE_PX_PER_CELL = 4    # image resolution: 4 px per 0.5 m cell = 12.5 cm per pixel


def heat_color(t):
    """0..1 -> (r, g, b) on the HEAT_STOPS scale."""
    t = max(0.0, min(1.0, float(t)))
    for (t0, c0), (t1, c1) in zip(HEAT_STOPS, HEAT_STOPS[1:]):
        if t <= t1:
            k = (t - t0) / (t1 - t0)
            return tuple(a + (b - a) * k for a, b in zip(c0, c1))
    return HEAT_STOPS[-1][1]


def _heat_colors(t):
    """Vectorised heat_color: array of 0..1 -> (..., 3) floats."""
    xs = [s[0] for s in HEAT_STOPS]
    return np.stack([np.interp(t, xs, [s[1][k] for s in HEAT_STOPS]) for k in range(3)], axis=-1)


def _gauss_blur(a, sigma_px):
    """Separable gaussian blur with edge padding."""
    if sigma_px <= 0:
        return a
    r = max(1, int(math.ceil(3.0 * sigma_px)))
    k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma_px) ** 2)
    k /= k.sum()
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r, r)
        p = np.pad(a, pad, mode="edge")
        n = a.shape[axis]
        a = sum(k[i] * (p[i:i + n, :] if axis == 0 else p[:, i:i + n]) for i in range(2 * r + 1))
    return a


def _smoothstep(e0, e1, x):
    t = np.clip((x - e0) / (e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _upsample(a, k):
    """Bilinear upsampling of a (rows, cols) array by an integer factor k (pixel centres aligned)."""
    def axis_weights(n):
        x = np.clip((np.arange(n * k) + 0.5) / k - 0.5, 0.0, n - 1.0)
        i0 = np.floor(x).astype(int)
        i1 = np.minimum(i0 + 1, n - 1)
        return i0, i1, x - i0
    r0, r1, wr = axis_weights(a.shape[0])
    c0, c1, wc = axis_weights(a.shape[1])
    top = a[r0][:, c0] * (1 - wc) + a[r0][:, c1] * wc
    bot = a[r1][:, c0] * (1 - wc) + a[r1][:, c1] * wc
    return top * (1 - wr)[:, None] + bot * wr[:, None]


def heat_image(grid, heat, px_per_cell=HEAT_IMAGE_PX_PER_CELL, blur_m=HEAT_BLUR_M, edge_m=HEAT_EDGE_M,
               prev_ref=None, return_ref=False, fixed_ref=None, gamma=1.0):
    """Raw heat per cell -> smooth RGBA image (uint8, rows x cols x 4) covering the grid bounds.
    Row 0 is the max-b edge ("north up"), column 0 the min-a edge. Heat is blurred only over walkable
    floor (normalised convolution, so it does not fade next to shelves), upsampled smoothly and cut out
    of fixtures and staff areas with a soft edge. Opacity grows with traffic; floor without traffic keeps
    a very faint HEAT_FLOOR_TINT, so the heatmap visibly covers the whole customer floor. No hard borders.
    The wide blur runs at grid resolution, so one image costs only a few milliseconds.
    Colour scale: heat is divided by its 97th percentile. If the caller passes the ref of the previous redraw as
    prev_ref, the ref used is HEAT_REF_KEEP x prev_ref + (1 - HEAT_REF_KEEP) x the current percentile (an EMA over
    redraws, so the colours do not pump as shoppers come and go). return_ref=True returns (rgba, ref_used) so the
    caller can feed it back next time. Defaults (no prev_ref, return_ref False) keep the old behaviour exactly."""
    walk = grid.walkable.T[::-1, :].astype(np.float64)          # (rows = ny, cols = nx), north up
    h = np.where(grid.walkable, heat, 0.0).T[::-1, :]
    sigma = blur_m / CELL_M
    t = _gauss_blur(h, sigma) / np.maximum(_gauss_blur(walk, sigma), 1e-6)
    key = (px_per_cell, edge_m)
    cache = getattr(grid, "_heat_edge_cache", None)
    if cache is None or cache[0] != key:      # the floor never changes for a grid: compute the edge mask once
        walk_px = np.kron(walk, np.ones((px_per_cell, px_per_cell))) > 0.5
        inside = _smoothstep(0.35, 0.75, _gauss_blur(walk_px.astype(np.float64), edge_m / (CELL_M / px_per_cell)))
        grid._heat_edge_cache = cache = (key, walk_px, inside)
    _, walk_px, inside = cache
    t = _upsample(t, px_per_cell)
    vals = t[walk_px & (t > 0)]
    ref = np.percentile(vals, 97) if len(vals) else 1.0
    if fixed_ref:
        ref = float(fixed_ref)               # day mode: one fixed scale, a quiet hour stays faint
    elif prev_ref is not None and len(vals):
        ref = HEAT_REF_KEEP * prev_ref + (1.0 - HEAT_REF_KEEP) * ref
    t = np.clip(t / max(ref, 1e-9), 0.0, 1.0)
    if gamma != 1.0:
        t = t ** gamma                       # gamma < 1 lifts faint heat (floor only walked over) above the fade-in
    a_heat = HEAT_MAX_ALPHA * _smoothstep(HEAT_FADE[0], HEAT_FADE[1], t) * inside
    a_floor = HEAT_FLOOR_ALPHA * inside
    # heat composited over the faint floor tint ("over" operator, straight alpha): smooth hand-over, no edges
    alpha = a_heat + a_floor * (1.0 - a_heat)
    w_heat = a_heat / np.maximum(alpha, 1e-6)
    rgb = _heat_colors(t) * w_heat[..., None] + np.asarray(HEAT_FLOOR_TINT) * (1.0 - w_heat)[..., None]
    rgba = np.empty(t.shape + (4,), dtype=np.uint8)
    rgba[..., :3] = np.round(rgb * 255.0)
    rgba[..., 3] = np.round(alpha * 255.0)
    return (rgba, ref) if return_ref else rgba


# ------------------------------------------------------------------ building mesh sampling
WALL_BAND_M = (0.15, 1.8)     # building geometry between these heights above the floor blocks walking
_BARY = {}


def _bary(n):
    if n not in _BARY:
        uv = [(i / n, j / n) for i in range(n + 1) for j in range(n + 1 - i)]
        _BARY[n] = np.array(uv, dtype=np.float64)
    return _BARY[n]


def building_samples(W, tris, axes, floor_h, bounds, units_per_m, step):
    """World points W (N,3) + triangles (T,3) -> (floor_pts, wall_pts) as (K,2) horizontal samples.
    floor = up-facing triangles at floor height; wall = geometry in the WALL_BAND_M height band."""
    a0, a1, up = axes
    if len(tris) == 0:
        return np.zeros((0, 2)), np.zeros((0, 2))
    T = W[tris]                                   # (T,3,3)
    h0, h1, z = T[:, :, a0], T[:, :, a1], T[:, :, up]
    inside = (h0.max(1) >= bounds[0]) & (h0.min(1) <= bounds[2]) & (h1.max(1) >= bounds[1]) & (h1.min(1) <= bounds[3])
    nrm = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    ln = np.linalg.norm(nrm, axis=1)
    valid = ln > 1e-9
    nz = np.zeros(len(T))
    nz[valid] = np.abs(nrm[valid, up]) / ln[valid]
    tol = 0.05 * units_per_m
    is_floor = inside & valid & (nz > 0.9) & (np.abs(z - floor_h).max(1) < tol)
    lo, hi = floor_h + WALL_BAND_M[0] * units_per_m, floor_h + WALL_BAND_M[1] * units_per_m
    is_wall = inside & valid & ~is_floor & (z.max(1) > lo) & (z.min(1) < hi)

    def sample(sel, band):
        out = []
        for tri in T[sel]:
            e = max(np.linalg.norm(tri[1] - tri[0]), np.linalg.norm(tri[2] - tri[0]), np.linalg.norm(tri[2] - tri[1]))
            n = int(min(max(1, math.ceil(e / step)), 400))
            uv = _bary(n)
            P = tri[0] + uv[:, :1] * (tri[1] - tri[0]) + uv[:, 1:] * (tri[2] - tri[0])
            if band:
                P = P[(P[:, up] > lo) & (P[:, up] < hi)]
            if len(P):
                out.append(P[:, [a0, a1]])
        return np.concatenate(out) if out else np.zeros((0, 2))

    return sample(is_floor, False), sample(is_wall, True)
