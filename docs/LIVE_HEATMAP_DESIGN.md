# Live heatmap from (simulated) CCTV - design and decisions

Status: design agreed with the owner on 2026-11-23, P3 pure-numpy module `live_heat.py` + `tests/test_live_heat.py` exist (unit tests only); P4 (Kit side: NOW glow + trail discs in dt_heatmap via `live_glow.py`) is implemented but NOT yet confirmed in Isaac Sim; the bridge and dashboard are not wired for the live heat. The 12 cameras also exist as real USD cameras with visible bodies + view cones (`dt_cctv.py` / `cctv_scene.py`, session layer `/DT_Cctv`) and the dashboard page Overview > Cameras (`#/overview/cameras`) switches the stream to one of them (implemented, NOT yet confirmed in Isaac Sim).
Everything here is simulation. Tags: **[owner]** decided by the owner, **[reasoning]** engineering reasoning,
**[assumed]** placeholder number that must be replaced by a measurement, **[unverified]** not checked.
Nothing in this document is legal advice or a compliance claim.

## 1. Why

The current floor heat is a decaying sum (half-life 90 s) normalised to the 97th percentile of the whole map. A shopper
walking over fresh floor adds ~0.5 heat units per 0.5 m cell, which after the 1 m blur is 0.1-0.4 of the scale and below
the opacity ramp (smoothstep 0.03-0.40), so they show no heat under them (offline probe by the simulation engineer; not
confirmed for each circled shopper in the owner's screenshot). The map answers "where were people recently", not
"where is someone now". The live heatmap needs its own fixed scale and its own "now" layer.

## 2. Data flow

```
ShopSim (true positions, unchanged)
  -> VirtualCamera x 6-8 : floor point -> pixel box (pinhole model)
  -> noise stage         : PERFECT | REALISTIC        <- a real edge box plugs in here instead
  -> PositionSource frame: {source_id, t_capture, t_send, fps, latency_ms, calib_ver, dropped,
                            detections[{t, track_id, conf, foot_quality, box px}]}
  -> back-projection     : box -> feet point (bottom-centre) -> inverse homography -> floor metres
  -> fusion              : each camera owns a floor region, detections outside it are ignored (no re-ID)
  -> accumulators on the existing 80x67 grid (0.5 m cells): NOW | TRAIL | LONG
     + counters: queue per checkout lane, count-in-polygon per zone
  -> 3D twin  |  staff dashboard page  |  anonymised public JSON for phone / kiosk
```

Semantics: an empty detection list with `dropped=false` means "looked, nobody there" (heat goes to zero in that
camera's region). `dropped=true` or no frame for > 2 s means "unknown": hold the last state 2 s, fade over 3 s, then
show the region grey "offline" - never as empty.

## 3. Decisions

| Area | Decision | From |
|---|---|---|
| Data source | v1 simulates CCTV boxes from ShopSim and runs them through the real chain | owner |
| Cameras | **12 virtual cameras (8 interior pole/truss mounts, 4 wall)**, chosen to cover the whole floor with real fixture heights read from the USD (blind 0.2 %, clear feet 87.1 %, seen by 2+ cameras 90.9 %); height 4.5 m, tilt 30 deg down, 90 deg hFOV, 1920x1080, range 1-18 m, 5 fps, ~1 s latency. C1 mounted above the east-wall fridge row accepted; ~0.2 % edge blind cells shown as "not covered". Checkout counter height 2.35 m kept as measured (may include a canopy; flagged). Superseded the earlier 6-8 camera choice (8 cameras: 69 % clear feet, 11.8 % blocked with real heights) | owner - specs **[assumed]**; coverage figures from preview_cctv_cameras.py, occluders = solid bounding boxes, people/carts not modelled |
| Noise | PERFECT and REALISTIC with a UI toggle; every noise value labelled ASSUMED | owner |
| NOW | last 2-3 s (EMA tau 2 s), fixed absolute scale 0..0.5 persons/m2 | owner |
| TRAIL | max-hold, half-life 20 s, same fixed scale | owner |
| LONG | today so far (sum of person-seconds), snapshot every 5 min to data/ (not in git) | owner |
| Seams | ownership per camera (may under-count at seams) | owner |
| Offline | grey "offline" after 2 s hold + 3 s fade | owner |
| Page | tab "Live heatmap" under Overview (`#/overview/live`), 3D twin visible, 2D mini-map, accuracy panel (truth vs reported, simulator mode only), queue per lane + wait range, zone occupancy, total in store; raw dots for staff only | owner |
| Phone / kiosk | read-only JSON every 5 s, store Wi-Fi only; separate simple kiosk layout | owner |
| Shopper view | low/medium/high per zone, wait ranges, min 3 people, 90 s delay, no dots/tracks; capacity per zone = placeholder from fixture floor area | owner - **[assumed]** |
| Scope | simulator-only v1; `?demo` replays a pre-generated snapshot (no TypeScript port of the chain) | owner |
| Tests | pure-Python unit tests + owner's visual confirmation in Isaac Sim; target: queue count within +/-1 person 90 % of the time in REALISTIC mode | owner - target **[assumed]** |
| Gaze | research only, deferred | owner |
| Legal | GDPR / India DPDP sign-off is an open item for the owner and a lawyer; no compliance claims in code, UI or docs | owner |
| Heat redraw | `HEAT_REDRAW_S = 2.0` stays for now, although it measurably stalls Kit (~225-270 ms per upload in logs/twin.log); fix is the pooled-disc NOW layer | owner |

## 4. Logic of each step (worked numbers from the simulation engineer, hand-checked [reasoning])

**Virtual camera.** Position (Xc, Yc, H), yaw, pitch a (down), image W x H, hFOV; f_px = (W/2)/tan(hFOV/2).
For a camera at the origin looking along +X: depth Zc = X cos a + H sin a, and
u = cx + f_px * (-Y)/Zc, v = cy + f_px * (-X sin a + H cos a)/Zc. This 3x3 map times K is the floor homography; its
inverse maps pixel -> floor and is valid only for pixels that touch the floor.
Example (W=1920, hFOV=90 deg -> f_px=960, H=4.5 m, a=30 deg, person 10 m ahead): Zc=10.91 m, foot pixel v=443,
head (1.7 m) v=294, box ~44 x 149 px, back-projection returns X=10.0 m.

**Why distance hurts.** At 10 m one pixel row is ~0.028 m (3 px = 8 cm); at 20 m ~0.088 m (3 px = 26 cm).
If the feet are hidden and the visible bottom is at height h, the estimate is X*H/(H-h): a person at 8 m behind a
0.9 m-high occlusion line is placed at 10 m (2 m too far, possibly inside a shelf). This is a systematic bias, not
jitter. A 0.5 deg camera rotation shifts positions ~0.23 m at 10 m.

**Noise stage (all [assumed], to be replaced by measurements).**

| Effect | Model | Assumed value |
|---|---|---|
| Position error | Gaussian, sigma(d)=s0+s1*d^2 | s0=0.10 m, s1=0.002 m/m2 (0.15 m @5 m, 0.30 @10 m, 0.90 @20 m) |
| Foot clipping | X*H/(H-h_vis) from fixture-shadow geometry | shelf height from the USD, person 1.7 m |
| Misses | Bernoulli | 5 % open floor, 30 % partly occluded |
| Dropout | camera silent 1-5 s (dropped=true) | 1 per hour per camera |
| False positives | fixed hot spots + random | 0.5 per min per camera |
| ID switch | two close tracks swap id | 2 % per crossing |
| Fragmentation | track ends, new id starts | mean track length 20 s |
| Overlap | same person in 2 cameras, until ownership removes it | on in overlap strips |
| Frame rate / latency | 5 fps, 1 s +/- 0.2 | |
| Calibration drift | slow rotation; jump event | 0.1 deg/day; 0.5 deg jump |

**Accumulators** (grid 0.5 m, dt = 0.2 s). Deposit kernel per detection: Gaussian with
sigma_total = sqrt(sigma_meas(d)^2 + sigma_display^2), mass = conf (<= 1 person), renormalised over walkable cells.
sigma_display = 0.75 m staff, 1.5 m shopper **[assumed]**.
- NOW: N <- N + a*(O-N), a = 1-exp(-dt/2 s), O = sum of kernels of the latest accepted detections.
- TRAIL: T <- max(T*2^(-dt/20 s), N). Max-hold, because a *sum* gives a walker only ~3 % of the scale (invisible).
- LONG: L <- L + N*dt; shown as L / elapsed (mean persons/m2), fixed per-store scale.

**Counters.** Queue: detections inside the lane polygon (from Checkout slot points, ~1.2 m wide), median of the last 5
frames; wait = queue x rolling-median service time, shown as a range. Zone occupancy: fixture rect + ACCESS_REACH_M (1.2 m).
Counts do not need track ids, so they are robust to ID switches.

**Shopper-safe aggregation.** Level = count / zone capacity (<33 % low, 33-66 % medium, >66 % high, 10 % hysteresis);
zones with < 3 people show as quiet; value published from t-90 s; wait times quantised to whole minutes (ranges).
Computed server-side; the phone never receives detailed data.

## 5. Where it plugs into this repo [verified by reading]

- New pure-numpy modules next to `store_sim.py`, unit tested with `./scripts/kit_python.sh -m unittest ...`.
- `dt_heatmap.py` (Kit side) calls them beside `sim.step`; `heat_image` gets an optional fixed reference (default
  behaviour unchanged). Keep ONE heat texture/material; NOW in 3D via a pool of soft discs created once and only
  transformed (like the customer dots). Hard rules in CLAUDE.md apply (no sc.Widget / sc.Points / sc.PolygonMesh).
- `twin_bridge.py`: optional `live` block in dtState + `live_heat` command; update `docs/DASHBOARD_CONTRACT.md` and
  `types.ts` together. The single-viewer stream cannot serve phones, hence the separate public JSON.
- `data_sources.py` is a stub nobody imports and keeps only the newest value per field; it does not fit a detection
  stream, so frames get their own queue.

## 6. Plan

P0 decisions (this document). P1 geometry: VirtualCamera, homography both ways, feet point, boxes from ground truth,
camera position proposal with view cones for owner approval. P2 noise + PositionSource + PERFECT/REALISTIC, accuracy
report vs ShopSim truth. P3 fusion + accumulators + counters. P4 Kit side (owner confirms in Isaac Sim: heat under every
shopper, no new stall in `[perf]`, stable for 30 min). P5 bridge + dashboard page. P6 public snapshot + phone/kiosk page.
P7 validation on real footage (replace every ASSUMED value). Optimisation review after P3.

## 7. Open items

- Real camera specs and footage (all geometry/noise numbers are assumed).
- Legal review (GDPR; India DPDP: the Act has no anonymisation standard, no private-sector legitimate-interest ground
  in s.7 per the sources read, main duties start ~May 2027 on a computed date from an unofficial mirror - verify
  against the Gazette). EDPB Guidelines 3/2019 v2.0 read: counting called "less intrusive"; biometrics only when
  technically processed to uniquely identify; retention beyond 72 h needs stronger justification; DPIA for systematic
  large-scale monitoring of publicly accessible areas. The text does not mention heat maps, head pose, gaze or whether
  anonymous coordinates are personal data.
- Trail is max-hold (owner decision); the owner may still ask for a side-by-side with a summed trail once previews exist.
- The startup crash in `UsdStage::GetPrimAtPath` (dt_info_panels `_build_registry`) while the stage loads is unfixed.
- Business value ranking (vendor-sourced, no independent ROI): queue/wait and zone occupancy first, flow second,
  per-second live heat without an action attached last.
