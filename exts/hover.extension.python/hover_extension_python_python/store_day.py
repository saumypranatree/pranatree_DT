"""Simulated store day for the twin (pure Python, no omni / pxr; unit tested in tests/test_store_day.py).

A whole store day (DAY_START_H .. DAY_END_H) is played in DAY_REAL_S real seconds (3 minutes). The time of day only
drives HOW MANY shoppers are in the store (CROWD_CURVE); the shoppers themselves walk at normal speed. The static floor
heat then remembers about ONE STORE HOUR (half-life = one day hour = DAY_REAL_S / day length real seconds), so it is
empty at 6 AM, faint at 9 AM, strong at 6 PM and thinning out at 11 PM.

Everything here is SIMULATED: CROWD_CURVE is an ASSUMED typical supermarket day, not measured footfall.
"""

DAY_START_H = 6.0
DAY_END_H = 23.0                 # after 11 PM the day starts again at 6 AM
DAY_REAL_S = 180.0               # 3 minutes per day (owner request)
DAY_HOURS = DAY_END_H - DAY_START_H
HOUR_REAL_S = DAY_REAL_S / DAY_HOURS          # real seconds per store hour (~10.6 s)
HEAT_HALF_LIFE_S = HOUR_REAL_S                # static heat = about the last store hour

# (hour of day, share of the maximum crowd). ASSUMED shape, linear in between.
CROWD_CURVE = ((6.0, 0.0), (7.0, 0.0), (9.0, 0.15), (12.0, 0.60), (15.0, 0.70), (18.0, 1.0), (21.0, 0.75), (23.0, 0.10))

# Colour scale of the static heat while the day runs: ONE fixed reference (persons-seconds per cell after blur), so a
# quiet hour looks faint instead of being stretched to full colour. Calibrated offline, see scripts/calibrate_day_heat.py.
DAY_HEAT_REF = 1.2447            # calibrated offline for 40 shoppers at 6 PM (scripts/calibrate_day_heat.py); 0 = percentile scale

DAY_HEAT_GAMMA = 0.5             # heat^0.5 before colouring: floor that is only walked over (not stood on) still shows colour,
                                 # while 6 AM stays empty and 9 AM stays sparse (measured offline: 35 % of the floor at 9 AM, ~90 % at 6 PM)


def crowd_share(hour):
    """0..1 share of the maximum number of shoppers at this hour of the day."""
    h = float(hour)
    pts = CROWD_CURVE
    if h <= pts[0][0]:
        return pts[0][1]
    for (h0, v0), (h1, v1) in zip(pts[:-1], pts[1:]):
        if h <= h1:
            return v0 + (v1 - v0) * (h - h0) / (h1 - h0)
    return pts[-1][1]


def target_customers(hour, max_customers):
    """Shoppers that should be in the store at this hour."""
    return max(0, min(int(max_customers), int(round(crowd_share(hour) * max_customers))))


def format_hour(hour):
    """6.5 -> '6:30 AM', 12 -> '12:00 PM', 23 -> '11:00 PM'."""
    minutes = int(round(float(hour) * 60.0)) % (24 * 60)
    h24, m = divmod(minutes, 60)
    h12 = h24 % 12 or 12
    return f"{h12}:{m:02d} {'AM' if h24 < 12 else 'PM'}"


class DayClock:
    """Time of day of the simulated store day. step(dt_real) advances it while playing; it wraps from DAY_END_H back to
    DAY_START_H."""

    def __init__(self, hour=DAY_START_H, playing=True):
        self.hour = DAY_START_H
        self.playing = bool(playing)
        self.set_hour(hour)

    def set_hour(self, hour):
        h = float(hour)
        if h != h:
            h = DAY_START_H
        self.hour = min(max(h, DAY_START_H), DAY_END_H)
        return self.hour

    def step(self, dt_real):
        """Advance by dt_real real seconds (ignored while paused). Returns True when the day wrapped around."""
        if not self.playing or dt_real <= 0:
            return False
        self.hour += float(dt_real) / HOUR_REAL_S
        if self.hour > DAY_END_H:
            self.hour = DAY_START_H + (self.hour - DAY_END_H) % DAY_HOURS
            return True
        return False

    def label(self):
        return format_hour(self.hour)
