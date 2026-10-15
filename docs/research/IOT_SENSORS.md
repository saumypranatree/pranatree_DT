# Real sensors and computer vision for the supermarket twin: shortlist

Status: research shortlist, not a purchase order. Researched on 2026-10-15. Every spec below comes from a page
opened during the research and is cited. Prices are as shown on the cited page on 2026-10-15. They are list or
reseller prices, mostly for EU/US frequency variants, and do not include Indian import duty or GST unless stated.

**What the labels mean**
- **VALIDATED**: the spec values in that row were read on the vendor's own product page, datasheet, or official
  documentation (the URL is cited).
- **PARTIAL**: some values come from the vendor page and others only from resellers or search summaries. The
  unconfirmed values are named.
- **UNVERIFIED**: no vendor spec page was opened, or the vendor page gives no numbers. Do not put these values
  in a client proposal without checking them.
- **"not verified"**: the value could not be confirmed and is left out on purpose. It is not a guess.

**Things to check for India before ordering any radio device**
1. **LoRaWAN band.** India uses IN865 (865-867 MHz). DoT notified the *Use of Low Power Equipment in the
   Frequency Band 865-868 MHz for Short Range Devices (Exemption from Licence) Rules, 2021* (G.S.R. 853(E)).
   Source: [thc.nic.in gazette copy](https://www.thc.nic.in/Central%20Governmental%20Rules/use%20of%20low%20power%20Equipment%20in%20the%20frequency%20band%20865%20to%20868%20MHz%20for%20Short%20Range%20Devices%20Exemption%20from%20Licence%20Rules,2021.pdf)
   and [DoT ETA clarification](https://dot.gov.in/sites/default/files/Clarification%20ETA%20865-867%20MHz.pdf?download=1).
   The power and duty-cycle limits in the 2021 text are **not verified**: the gazette copy is a scan, and
   secondary sources disagree. Order **IN865** SKUs only. Ask the vendor or importer for the WPC **ETA**
   (Equipment Type Approval) of each radio device.
2. **AWS IoT Core for LoRaWAN is not available in ap-south-1 (Mumbai).** Its endpoint table lists only us-east-1,
   us-west-2, eu-west-1, eu-central-1, ap-northeast-1, ap-southeast-2 and sa-east-1
   ([AWS IoT Wireless endpoints](https://docs.aws.amazon.com/general/latest/gr/iot-lorawan.html)). It also supports
   only the EU863-870, US902-928, AU915 and AS923-1 bands, and **IN865 is not among them**
   ([AWS doc](https://docs.aws.amazon.com/iot-wireless/latest/developerguide/lorawan-rfregion-permissions.html)).
   So the LoRaWAN network server has to run **on the gateway** (or self-hosted, e.g. ChirpStack). The gateway then
   publishes decoded JSON over MQTT/TLS to AWS IoT Core in ap-south-1. See area 7.
3. **Disruptive Technologies** sensors use 868/915 MHz SecureDataShot radio. Neither frequency is inside India's
   865-867 MHz band, and the Cloud Connector's cellular roaming is stated as Europe and North America only
   ([DT Cloud Connector](https://www.disruptive-technologies.com/cloud-connector)). Do not use DT in India unless
   DT confirms an India-legal variant.

---

## Where each reading goes in the twin

The twin already shows every value below as a simulation. The real feed replaces it via
`twin_bridge.py` -> `dtState` (see `docs/DASHBOARD_CONTRACT.md`, `dashboard/src/twin/types.ts`).

| Real reading | TwinState field | Note |
|---|---|---|
| Cabinet air / product probe temperature | `fixtures[<prim>].temperature_c` (types `wall_fridge`, `fridge`, `meat_fridge`, `vending`, `bakery`) | Alert ranges are in `ALERTS.tempRangeC` |
| Glass-door contact | `fixtures[<prim>].door_status` (`'OPEN'`/`'CLOSED'`) | The twin has one status per cabinet prim. With 5 doors per cabinet, report OPEN if any door is open, or extend the contract with per-door states |
| Per-cabinet electrical power | `fixtures[<prim>].power_w` | A CT-only sensor gives amps, so W = V x I x PF is an **estimate** (see area 4) |
| Lighting circuit power | `store_lights.power_w`, `outdoor_lights.power_w` | Total = non-light `fixtures[*].power_w` + store_lights + outdoor_lights (contract rule) |
| Shelf stock | `fixtures[<prim>].stock_percent`, `num_products` | `ALERTS.lowStockPercent = 30` |
| Air temperature / RH / CO2 | `environment.air_temp_c`, `humidity_pct`, `co2_ppm`; set `environment.simulated = false` | `ALERTS.env` thresholds already match common IAQ ranges |
| PM2.5 / TVOC | **no field yet** | Needs a contract change (`environment.pm25_ugm3`, `tvoc_index`) on both sides |
| People in store, visits, time in store | `store.customers`, `store.visits_total`, `store.avg_time_in_store_min`, `environment.people` | Entrance counter in/out balance; staff exclusion needed for `customers` |
| Zone / aisle visits and dwell | `zones[].visits_per_hour`, `aisles[].visits_per_hour`, `store.avg_stop_s` | From region counting or CV tracking |
| Checkout queue | `checkouts[].queue`, `avg_wait_s`, `served`, `open` | `ALERTS.longQueue = 4` |
| Heatmap / customer dots | heatmap layer (currently fed by `store_sim.py`) | Needs track positions (x, y) in store coordinates from CV / stereo sensors |
| Carts / baskets | `store.carts`, `store.baskets` | Only CV (object detection) or cart-fill features; see area 5 |

---

## 1. Fridges and cold chain (8 wall cabinets x 5 glass doors, meat fridges, vending)

| # | Product / model | Vendor | Measures | Accuracy / spec | Connectivity | Power / battery life | Approx price (source, date) | India availability | Status | Source |
|---|---|---|---|---|---|---|---|---|---|---|
| 1a | **TS302** (2-channel) / TS301 (1-channel) with SP11 PT100 food-grade probe + SS21 magnetic door switch | Milesight | Probe temperature, door open/close (TS302: 1 probe + 1 door switch, or 2 probes). LCD display, threshold alarms, 10,000-record local storage, EN12830 listed | Food-grade PT100: -40..125 °C, ±0.4 °C. Regular PT100: ±0.5 °C (-40..40 °C). Door switch gap max 3 cm, 150 cm cable. IP65 | LoRaWAN Class A, **IN865** band listed. D2D | 2 x 4000 mAh ER18505 or USB-C. TS302 + PT100 + door: >5.2 yr (SF7) / ~3.9 yr (SF10, EU868), 10-min interval, lab | TS302 €85.90, TS301 €74.80 (probes extra) - [invibitshop](https://www.invibitshop.com/collections/milesight), 2026-10-15 | IN865 SKU exists (vendor page). Indian reseller **not verified** | **VALIDATED** (specs) | [milesight.com/.../ts30x](https://www.milesight.com/iot/product/lorawan-sensor/ts30x) |
| 1b | **EM300-MCS** | Milesight | Door contact + air temp/RH | Gap 20-30 mm. Temp ±0.3 °C (0..70 °C), ±0.6 °C (-30..0 °C). RH ±3 % (10-90 %). IP67 | LoRaWAN, IN865 listed | 4000 mAh ER18505 (8000 mAh option). >10 yr SF7, ~4.5 yr SF10 EU868 (10 min, 48 triggers/day, lab) | Price **not verified** | **not verified** | **VALIDATED** (specs) | [milesight.com/.../em300-mcs](https://www.milesight.com/iot/product/lorawan-sensor/em300-mcs) |
| 1c | **WS301** (door contact only, small) | Milesight | Door open/close, tamper | Gap 10-15 mm. Operating -20..+60 °C. **IP20** (mount on the outside of the door frame, not inside the cabinet) | LoRaWAN, IN865 listed | 1200 mAh ER14250. ~6.8 yr SF7 / 4.2 yr SF10 EU868 (30 triggers/day) | Price **not verified** | **not verified** | **VALIDATED** (specs) | [milesight.com/.../ws301](https://www.milesight.com/iot/product/lorawan-sensor/ws301) |
| 1d | **EM500-PT100** (T050 / T200) | Milesight | PT100 probe temperature (deep-freeze range possible) | Range T050: -200..50 °C, T200: -50..200 °C. Resolution 0.1 °C. 3-wire. IP67. **Accuracy not on vendor page**: resellers say ±0.5 °C, **not verified** | LoRaWAN, IN865 listed | 19000 mAh ER34615, up to 10 yr (10 min, lab) | T200 €139.80, T050 €151.80 - [invibitshop](https://www.invibitshop.com/collections/milesight), 2026-10-15 | **not verified** | **PARTIAL** | [milesight.com/.../em500-pt100](https://www.milesight.com/iot/product/lorawan-sensor/em500-pt100) |
| 1e | Wireless Temperature Sensor (3rd gen) | Disruptive Technologies | Temperature (19x19x3.5 mm sticker) | ±0.25 °C calibrated. -40..85 °C. IP68. 30 s sampling | SecureDataShot 868/915 MHz -> Cloud Connector (Ethernet/LTE) | Up to 15 yr, non-replaceable | Price **not verified** | **Not recommended for India** (radio band, see above) | **VALIDATED** (specs) | [DT temperature sensor](https://www.disruptive-technologies.com/sensors/temperature-sensor) |
| 1f | LHT65N + E3 DS18B20 flat probe | Dragino | Built-in temp/RH (SHT20) + external probe | **No accuracy on vendor page**: not verified | LoRaWAN, IN865 in part list | 2400 mAh, ">10 yr" (conditions not stated) | **not verified** | **not verified** | **UNVERIFIED** | [dragino.com LHT65N](https://www.dragino.com/products/temperature-humidity-sensor/item/151-lht65n.html) |

**Pick: Milesight TS302 + SP11 food-grade PT100 + SS21 door switch, one per cabinet (8 wall cabinets, each meat
fridge, each vending machine), plus WS301 on the other 4 doors of each 5-door wall cabinet (32 units).**
Why: the vendor publishes EN12830, HACCP-oriented alarms, a probe accuracy of ±0.4 °C and an IN865 SKU, and one
LoRaWAN gateway covers the whole store. The PT100 probe sits in a glycol bottle or among the products, so it
reads product temperature rather than door-opening air spikes. If the client accepts one door state per
cabinet, drop the WS301s.
Feeds: `fixtures[<cabinet prim>].temperature_c` and `door_status` (OR of the 5 doors). WS301/TS302 alarms are
the real version of the twin's `door_open` / `fridge_failure` incidents.

---

## 2. Shelves: stock level and shopper visits / dwell per aisle

| # | Product / model | Vendor | Measures | Accuracy / spec | Connectivity | Power | Approx price | India availability | Status | Source |
|---|---|---|---|---|---|---|---|---|---|---|
| 2a | **Captana** with ShelfEye shelf camera (VusionGroup / SES-imagotag; also sold by Panasonic) | VusionGroup / Panasonic | Out-of-stock, planogram compliance, facing validation, real-time stockout alerts, time-lapse | 12 MP with AI autofocus. Up to 250 products per camera. Shelf length **inconsistent on vendor page (3 m vs 5 m)**. GDPR compliant (vendor claim) | V:IoT low-power protocol to Vusion Cloud. NFC/Wi-Fi setup | Rechargeable battery, motion sensor to save battery | Not published (quote) | **not verified** | **PARTIAL** (vendor page, one internal conflict) | [Panasonic Captana](https://eu.connect.panasonic.com/de/en/products/supply-chain-solutions/captana) |
| 2b | **ShelfWatch Camera** | ParallelDots | On-shelf availability, share of shelf, planogram compliance, misplaced SKUs | 13 MP. **No accuracy figure published** | Wi-Fi 5, BT 5.1. Images sync to cloud for AI | 3600 mAh rechargeable (runtime not stated) | Not published | Company location not stated on page: **not verified** | **PARTIAL** | [paralleldots.com shelf camera](https://www.paralleldots.com/paralleldots-shelf-camera) |
| 2c | **Smart AI Camera** (with Nebular ESL) | Hanshow | Product + ESL recognition, OOS gaps, planogram | "Up to 95 % accuracy" (vendor article, 2023-10-06). Power/coverage not stated | "Straightforward network configuration" (no detail) | not stated | Not published | **not verified** | **UNVERIFIED** (marketing article only) | [hanshow.com article](https://www.hanshow.com/en/news/exploring-hanshow%27s-smart-ai-camera:-revolutionizing-retail-monitoring) |
| 2d | **Smart Bay** (WeightAI load sensors under each shelf) | SHEKEL | Per-shelf stock by weight signature, add/remove events, shelf-interaction dwell | "99.8 % product recognition" (no test conditions). No cameras/RFID | Cloud dashboard. Network type not stated | not stated | Not published (demo request) | **not verified** | **UNVERIFIED** (no numeric hardware spec) | [shekel.ai Smart Bay](https://www.shekel.ai/product/smart-bay/) |
| 2e | Visits / dwell per aisle: **Milesight VS125** stereo counter over aisle ends | Milesight | Up to 4 regions with dwell time, 4 counting lines, heat map | "99.8 %" (vendor claim). Mount 2.2-6 m | Ethernet PoE / LTE. MQTT(s), HTTP(s) | PoE 802.3af, ~5-7 W | VS125-P €429.50 - [invibitshop](https://www.invibitshop.com/collections/milesight), 2026-10-15 | **not verified** | **VALIDATED** (specs) | [milesight.com/.../vs125](https://www.milesight.com/iot/product/lorawan-sensor/vs125) |

Electronic shelf labels (Hanshow Nebular, VUSION) show prices. They do **not** measure stock, so they are left
out as stock sensors.

**Pick (stock): pilot one shelf-camera vendor (Captana or ParallelDots) on the "top-performing" shelves only.
Don't use load cells.** Why: cameras need no shelf rebuild and give planogram data as well. Load-cell
shelving has no verifiable public spec (2d). The alternative to a commercial camera is a self-built model on the
store's own CCTV (see area 6), trained on **client-owned** images. The public SKU-110K shelf dataset is
**academic / non-commercial only** ([SKU110K repo](https://github.com/eg4000/SKU110K_CVPR19)), so it cannot be
used to train a client product.
**Pick (visits/dwell): region counting from the same CCTV + DeepStream pipeline as area 5, or VS125 units at aisle
heads where no CCTV covers the aisle.**
Feeds: `fixtures[<shelf prim>].stock_percent` / `num_products`, `aisles[].visits_per_hour`, `aisles[].top_item`
(needs POS, not sensors), `zones[].visits_per_hour`, `store.avg_stop_s`.

---

## 3. Store environment (air temperature, RH, CO2 NDIR, optional PM2.5 / TVOC)

| # | Product / model | Vendor | Measures | Accuracy / spec | Connectivity | Power / battery | Approx price | India availability | Status | Source |
|---|---|---|---|---|---|---|---|---|---|---|
| 3a | **AM307** | Milesight | Temp, RH, **CO2 (NDIR)**, TVOC (MOX), pressure, light, PIR. 4.2" E-ink display | Temp ±0.2 °C (0..60 °C). RH ±2 %. CO2 400-5000 ppm ±(30 ppm + 3 %). Pressure ±0.5 hPa. IP30 | LoRaWAN, IN865 listed | 4 x 2700 mAh ER14505 or USB-C. ~3.9 yr SF7 / 3.1 yr SF10 EU868 (10 min, lab) | US$320 "from" for the whole AM300/AM300L series listing (so the AM307 price itself is **not verified**) - [store.mcci.com](https://store.mcci.com/collections/milesight), 2026-10-15 | **not verified** | **VALIDATED** (specs) | [milesight AM300 series page](https://www.milesight.com/iot/product/lorawan-sensor/am319) |
| 3b | **AM308** | Milesight | AM307 set + **PM2.5 / PM10** (laser scattering) | PM 0-1000 µg/m³, ±10 µg/m³ (0-100). Other values as AM307 | LoRaWAN, IN865 listed | Battery ~1.3 yr SF7 (10 min). **Use USB-C power** | **not verified** | **not verified** | **VALIDATED** (specs) | same page as 3a |
| 3c | **AM319** | Milesight | Temp, RH, CO2 (**photoacoustic**, not classic NDIR), PM2.5/PM10, TVOC, HCHO or O3, pressure, PIR | CO2 400-2000 ppm ±(50 ppm + 5 %) | LoRaWAN Class A/C | **USB-C only** | **not verified** | **not verified** | **VALIDATED** (specs) | same page as 3a |
| 3d | **ERS CO2** | ELSYS | CO2, temp, RH, light, PIR | **No accuracy on vendor page** | LoRaWAN | Up to 10 yr (conditions vary) | **not verified** | **not verified** | **UNVERIFIED** | [elsys.se ERS CO2](https://www.elsys.se/en/ers-co2/) |
| 3e | DIY: **SCD41** module (for an ESP32 Wi-Fi/MQTT build) | Sensirion | CO2 (photoacoustic NDIR), temp, RH | CO2 400-5000 ppm. Several accuracy rows (best ±50 ppm ±2.5 % m.v.). Temp ±0.8 °C typ, RH ±6 % typ. 2.4-5.5 V | I2C (component, not a product) | 15 mA avg | **not verified** | **not verified** | **VALIDATED** (component specs) | [sensirion.com SCD41](https://sensirion.com/products/catalog/SCD41) |

**Pick: 2 x Milesight AM307 on the sales floor (e.g. near the entrance and at the back), plus 1 x AM308 on USB
power if PM2.5 is wanted.** Why: true NDIR CO2 at ±(30 ppm + 3 %), years on battery, the same LoRaWAN gateway as
the fridges, and an IN865 SKU. The twin's model has one sensor for the whole floor, so average the readings
or use the nearer one.
Feeds: `environment.air_temp_c`, `environment.humidity_pct`, `environment.co2_ppm`, `environment.simulated=false`.
`ventilation_failure` / `ac_failure` then become real alarms when the `ALERTS.env` thresholds are crossed.
PM2.5/TVOC need new contract fields.

---

## 4. Power consumption (mains, sub-circuits, lighting, refrigeration)

| # | Product / model | Vendor | Measures | Accuracy / spec | Connectivity | Power | Approx price | India availability | Status | Source |
|---|---|---|---|---|---|---|---|---|---|---|
| 4a | **Conzerv EM6400NG / NG+** panel meter (+ customer CTs) | Schneider Electric | 3-phase instrumentation, energy, THD up to 15th harmonic | Class 1.0 (METSEEM6400NGRSCL1) or Class 0.2 (METSEEM6400NGRSCL2), per product titles. CT input and Modbus register details **not on the visible page** | RS485 (Modbus per Schneider India FAQ, **not verified** on product page) | Panel meter, mains | INR price needs login on Schneider India e-shop: **not verified** | **Yes**: listed on Schneider **India** e-shop | **PARTIAL** | [se.com/in METSEEM6400NGRSCL1](https://www.se.com/in/en/product/METSEEM6400NGRSCL1/), [eshop.se.com/in Cl 0.2](https://eshop.se.com/in/em6400ng-conzerv-power-and-energy-meter-inst-pulse-rs485-thd-15th-har-class-0-2.html) |
| 4b | **Shelly Pro 3EM** (3 x 120 A CTs included) | Shelly | V, I, P, energy per phase + neutral current | Class B (active energy). V ±1 %. I ±1 % (2-120 A), ±5 % (0-1 A). 45 days of 1-min data on the device | Ethernet, Wi-Fi, BT 4.2. **MQTT**, HTTP, WebSocket (TLS) | 100-260 VAC, <3 W, DIN rail | US$154.95 - [ameridroid](https://ameridroid.com/products/shelly-pro-3em), 2026-10-15 | **not verified** | **VALIDATED** (specs) | [kb.shelly.cloud Pro 3EM](https://kb.shelly.cloud/knowledge-base/shelly-pro-3em) |
| 4c | **Shelly Pro 4PM V2** (4 metered relay channels) | Shelly | Per-channel V / I / P (one refrigeration circuit per channel) | 16 A per channel, 40 A total. **Metering accuracy not stated** on KB page | Ethernet, Wi-Fi, BT. MQTT | 110-240 VAC, <4 W | **not verified** | **not verified** | **PARTIAL** | [kb.shelly.cloud Pro 4PM V2](https://kb.shelly.cloud/knowledge-base/shelly-pro-4pm-v2) |
| 4d | **CT101** (100 A) / CT103 (250 A) / CT105 (500 A) | Milesight | **Current only** (RMS + accumulated) | ±1 % above 5 A, ±3 % at or below 5 A. CT101 min reporting current 1.5 A (1-min interval). IP30 | LoRaWAN (+ MQTT via gateway) | Self-powered from the measured conductor (or USB-C). 12 h backup | CT101 €75.50, CT103 €86.50 - [invibitshop](https://www.invibitshop.com/collections/milesight), 2026-10-15 | **not verified** | **VALIDATED** (specs) | [milesight.com/.../ct10x](https://www.milesight.com/iot/product/lorawan-sensor/ct10x) |

**Pick: Shelly Pro 3EM on the store mains, plus one each on the lighting and refrigeration distribution boards.
Use Pro 4PM channels (or CT101 clamps where rewiring is not allowed) per cabinet circuit.** Why: real kW
(not just amps) over Ethernet + MQTT straight into AWS IoT Core, with no gateway. If the client's electrical
contractor needs an Indian-sourced, panel-mount, Modbus meter, use the **Schneider EM6400NG** (verified on
Schneider's India store) behind a Modbus-to-MQTT gateway. CT101 reports amps only, so `power_w` = 230 V x I x
assumed PF, and must be shown as an estimate.
Feeds: `fixtures[<fridge prim>].power_w`, `store_lights.power_w`, `outdoor_lights.power_w`, and the
`store_lights.history.total_w` series.

---

## 5. Customer counting, time in store, heatmap, checkout queues

| # | Product / model | Vendor | Measures | Accuracy / spec | Connectivity | Power | Approx price | India availability | Status | Source |
|---|---|---|---|---|---|---|---|---|---|---|
| 5a | **VS125** AI stereo-vision counter | Milesight | In/out (4 lines, U-turn filter), 4 regions with dwell, heat map, staff exclusion (lanyard/badge/UWB), children/adult | "99.8 %" (vendor claim). Mount 2.2-6 m (LW: 1.9-3.5 m). 101° x 70° FoV. Up to 16 units stitched | Ethernet PoE, Wi-Fi (config), LTE variant. MQTT(s), HTTP(s), webhooks. **No LoRaWAN** | PoE 802.3af, ~5.1-6.9 W | VS125-P €429.50 - [invibitshop](https://www.invibitshop.com/collections/milesight), 2026-10-15 | **not verified** | **VALIDATED** (specs; accuracy is a vendor claim) | [milesight.com/.../vs125](https://www.milesight.com/iot/product/lorawan-sensor/vs125) |
| 5b | **VS133 / VS135** AI ToF counter | Milesight | In/out, 4 regions + dwell, U-turn filter, staff detection, cart fill level (not LoRaWAN version), heat maps | "99.8 %" (vendor claim). VS133 mount ≤3.5 m. VS135 high-ceiling ≤6.5 m. 940 nm ToF (no RGB image) | Ethernet PoE, LTE, Wi-Fi HaLow, LoRaWAN variant (page contradicts itself for VS133). MQTT(s), HTTP(s) | PoE+ 802.3at. VS133-P 9.4 W typ | **not verified** | **not verified** | **VALIDATED** (specs; accuracy is a vendor claim) | [milesight.com/.../vs133](https://www.milesight.com/iot/product/lorawan-sensor/vs133) |
| 5c | **PF-L** 3D sensor (+ SPIDER for queues and large areas) | Xovis | Counting, large-area tracking, occupancy, dwell, queue (SPIDER), staff exclusion | Mount 2-6 m (vendor page). Coverage "up to 8x PC-Series". Accuracy, interfaces and queue specs **not on the vendor page**. MQTT(S) appears in the selection guide, but the column is not confirmed | not verified | not verified | Not published | **not verified** | **PARTIAL** | [xovis.com PF-series](https://www.xovis.com/technology/sensor/pf-series), [xovis.com retail](https://www.xovis.com/solutions/retail) |
| 5d | AXIS P8815-2 3D People Counter | Axis | Stereo in/out | - | - | - | - | - | **Discontinued** (replaced by AXIS Object Analytics, support to 2031) | [axis.com](https://www.axis.com/products/axis-p8815-2) |
| 5e | Existing CCTV + **DeepStream** + PeopleNet + tracker | NVIDIA (see area 6) | Person tracks -> in-store count, ROI occupancy, line crossing, heatmap positions, queue length per checkout ROI | See area 6 | RTSP in. MQTT / Kafka / AMQP out (nvmsgbroker) | Jetson / dGPU | Software free, hardware extra | n/a | **VALIDATED** (features) | [DeepStream overview](https://docs.nvidia.com/metropolis/deepstream/dev-guide/text/DS_Overview.html), [nvdsanalytics](https://docs.nvidia.com/metropolis/deepstream/dev-guide/text/DS_plugin_gst-nvdsanalytics.html) |

**Pick: Milesight VS125 at the entrance(s) for the authoritative in/out count. Use the CCTV + DeepStream pipeline
(area 6) for the heatmap, aisle visits and checkout queues.** Why: a dedicated stereo counter with staff
exclusion is the robust way to get `store.customers` (in minus out). The twin's heatmap and per-checkout queue
need floor positions, which only full-area tracking gives (CCTV + CV, or several stitched VS125 / Xovis
units). If the client prefers no video analytics, Xovis full-area tracking with SPIDER queues is the commercial
alternative, but its numeric specs must be confirmed from the Xovis datasheet first.
Feeds: `store.customers`, `store.visits_total`, `store.avg_time_in_store_min` (from enter/exit timestamps),
`environment.people`, `checkouts[].queue` / `avg_wait_s` (ROI occupancy + dwell per checkout lane),
heatmap layer (track positions mapped to stage cm via a floor homography).

---

## 6. Computer-vision models and software (licence matters for a client product)

| # | Model / software | Owner | Use | Licence (as checked) | Performance (as published) | Status | Source |
|---|---|---|---|---|---|---|---|
| 6a | **PeopleNet** (DetectNet_v2, ResNet34) | NVIDIA (NGC / TAO) | Person / bag / face detection | Model EULA linking the **NVIDIA Open Model License** (commercial use allowed, needs a "Licensed by NVIDIA Corporation under the NVIDIA Open Model License" notice). NGC page: "ready for commercial use". Runs only with TAO, DeepStream or TensorRT | v2.6 FP16 generic: precision 91.82, recall 88.60. INT8 on Jetson Orin NX: 140 (GPU, trtexec, units not stated) | **VALIDATED** | [NGC PeopleNet](https://catalog.ngc.nvidia.com/orgs/nvidia/teams/tao/models/peoplenet), [NVIDIA Open Model License](https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/) |
| 6b | **DeepStream SDK 9.1** | NVIDIA | Video pipeline: decode, infer, track (Gst-nvtracker), analytics (ROI filter, overcrowding, direction, line crossing), msg broker (Kafka, MQTT, AMQP, Azure IoT) | DeepStream EULA (linked from docs). The sample-apps repo licence is reported by GitHub as NOASSERTION: **check** | Jetson AGX Thor / Orin, T4/Ampere/Ada/Blackwell. Ubuntu 24.04 | **VALIDATED** (features) | [DS overview](https://docs.nvidia.com/metropolis/deepstream/dev-guide/text/DS_Overview.html), [nvdsanalytics](https://docs.nvidia.com/metropolis/deepstream/dev-guide/text/DS_plugin_gst-nvdsanalytics.html) |
| 6c | **Ultralytics YOLO** (YOLOv8/11/...) | Ultralytics | Detection / tracking | **AGPL-3.0** (GitHub). A closed-source commercial product or SaaS needs a paid **Enterprise License** (price on request) | - | **VALIDATED** (licence) | [ultralytics.com/license](https://www.ultralytics.com/license), GitHub API `ultralytics/ultralytics` -> AGPL-3.0 |
| 6d | **RF-DETR** Nano/Small/Medium/Large | Roboflow | Detection (fine-tune for persons, products, shelf gaps) | **Apache-2.0** for N/S/M/L and the `rfdetr` package. **PML 1.0** for Atto/Femto/Pico/XL/2XL and `rfdetr_plus` | COCO AP50:95 Nano 48.4 @2.3 ms ... Large 56.5 @6.8 ms (T4, TensorRT FP16, vendor-measured) | **VALIDATED** | [github.com/roboflow/rf-detr](https://github.com/roboflow/rf-detr) |
| 6e | **YOLOX** | Megvii | Detection | **Apache-2.0** (GitHub API) | not checked | **VALIDATED** (licence only) | github.com/Megvii-BaseDetection/YOLOX |
| 6f | **RT-DETR** (original repo) | lyuwenyu | Detection | **Apache-2.0** (GitHub API) | not checked | **VALIDATED** (licence only) | github.com/lyuwenyu/RT-DETR |
| 6g | **ByteTrack** | ifzhang | Multi-object tracking (IDs for time in store / dwell) | **MIT** (GitHub API) | not checked | **VALIDATED** (licence only) | github.com/ifzhang/ByteTrack |
| 6h | **supervision** | Roboflow | Zones, line counters, heatmaps, tracking glue (Python) | **MIT** (GitHub API) | - | **VALIDATED** (licence only) | github.com/roboflow/supervision |
| 6i | **SKU-110K** dataset | Trax / authors | Dense shelf-product detection training data | **Academic / non-commercial only**: not usable for a client product | - | **VALIDATED** (terms) | [SKU110K repo](https://github.com/eg4000/SKU110K_CVPR19) |
| 6j | Commercial shelf CV | VusionGroup Captana, ParallelDots ShelfWatch, Hanshow | OOS / planogram as a service | Proprietary | See area 2 | see area 2 | see area 2 |

Edge hardware reference: **Jetson Orin Nano Super Developer Kit**: 67 INT8 TOPS, 8 GB LPDDR5, 7-25 W
([nvidia.com](https://www.nvidia.com/en-us/autonomous-machines/embedded-systems/jetson-orin/nano-super-developer-kit/)).
The page gives no price (it points to partners), so the price is **not verified**. How many camera streams one
Orin Nano can run for PeopleNet + tracker is **not verified**. Benchmark it on the client's cameras.

**Pick: DeepStream + PeopleNet (or a fine-tuned RF-DETR-S/M, Apache-2.0) + the built-in nvtracker or ByteTrack (MIT),
with nvdsanalytics ROIs per checkout lane and per aisle, publishing over MQTT.** Why: every component has a
licence that allows a closed-source client product. **Avoid Ultralytics YOLO unless the client buys the
Enterprise licence.** AGPL-3.0 would require publishing the whole product's source, and the licence page says
SaaS/API use is covered too. For shelf OOS, buy a service (area 2) or train RF-DETR on client-owned images.
Never train on SKU-110K.
Privacy note: run inference on-premises and send only counts and anonymous track coordinates to AWS, never video.
India's DPDP Act obligations for CCTV analytics were **not researched**. Get legal review.

---

## 7. Connectivity, gateway and AWS ingestion (deployment region ap-south-1, Mumbai)

| # | Item | Vendor | Role | Key facts | Price | India availability | Status | Source |
|---|---|---|---|---|---|---|---|---|
| 7a | **UG65** indoor LoRaWAN gateway | Milesight | Gateway + **embedded network server** + payload decoders for all Milesight sensors above | 8 channels. **IN865** band. LoRaWAN 1.0/1.0.2 Class A/B/C. Backhaul GbE (PoE PD 802.3af) / Wi-Fi / optional 4G. Integrations: **MQTT(s)**, HTTP(s), BACnet, Modbus TCP. IP65. 2.9 W typ | **₹46,214 - ₹55,100** (GST not stated) - [Tynatech IoT Market](https://iotmarket.tynatech.in/product/lorawan-indoor-gateway/), 2026-10-15. EU: €322.50 - [invibitshop](https://www.invibitshop.com/collections/milesight) | **Yes**: Indian reseller lists the IN865 variant (stock "contact for availability") | **VALIDATED** (specs + Indian listing) | [milesight.com/.../ug65](https://www.milesight.com/iot/product/lorawan-gateway/ug65) |
| 7b | **AWS IoT Core** (ap-south-1) | AWS | MQTT broker for all devices / gateways | Available in Mumbai: `data-ats.iot.ap-south-1.amazonaws.com`. MQTT 8883 (X.509) or 443 with ALPN `x-amzn-mqtt-ca`. TLS 1.2/1.3 | Usage-based (not researched) | n/a | **VALIDATED** | [AWS IoT Core endpoints](https://docs.aws.amazon.com/general/latest/gr/iot-core.html), [protocols](https://docs.aws.amazon.com/iot/latest/developerguide/protocols.html) |
| 7c | **AWS IoT SiteWise** (ap-south-1) | AWS | Asset models (store -> cabinet -> sensor), time-series storage, metrics, alarms | Endpoint `iotsitewise.ap-south-1.amazonaws.com`. Ingest from IoT Core rules (MQTT) or API | Usage-based (not researched) | n/a | **VALIDATED** | [SiteWise endpoints](https://docs.aws.amazon.com/general/latest/gr/iot-sitewise.html), [What is SiteWise](https://docs.aws.amazon.com/iot-sitewise/latest/userguide/what-is-sitewise.html) |
| 7d | AWS IoT Core **for LoRaWAN** | AWS | Cloud LNS | **Not in ap-south-1. IN865 not supported.** | - | - | **VALIDATED** (as *not usable*) | [endpoints](https://docs.aws.amazon.com/general/latest/gr/iot-lorawan.html), [bands](https://docs.aws.amazon.com/iot-wireless/latest/developerguide/lorawan-rfregion-permissions.html) |
| 7e | Wi-Fi / Ethernet devices with native MQTT | Shelly Pro 3EM / 4PM, Milesight VS125 / VS133, DeepStream nvmsgbroker | Publish straight to IoT Core (or via a local broker) | MQTT confirmed on the vendor pages cited in areas 4-6. Whether each device can load AWS X.509 client certificates is **not verified**. Use a local bridge (e.g. Mosquitto or Greengrass) if a device cannot | - | - | **PARTIAL** | see areas 4-6 |
| 7f | Zigbee / BLE | - | - | Not shortlisted: no IN865-style regulatory issue, but no product in this list needed it, and none was validated | - | - | not researched | - |

**Pick: one Milesight UG65 (IN865, PoE) running its embedded network server. It decodes all LoRaWAN sensors
(TS302, WS301, AM307/308, CT101) and publishes JSON over MQTT/TLS to AWS IoT Core ap-south-1.** Wired devices
(Shelly meters, VS125 counters, DeepStream box) publish MQTT on the store LAN to a small edge bridge (Mosquitto or
AWS IoT Greengrass) that forwards to IoT Core with X.509 certificates. IoT Core rules fan out to (a) SiteWise
for history and alarms and (b) the twin bridge, which maps topics to `TwinState` fields (table at the top).
Whether one UG65 covers the whole building is **not verified** (vendor range figures are outdoor). Do a site
RF survey before ordering.

Suggested topic layout (a proposal, not a vendor requirement):
`store/<store_id>/fixture/<prim-path-slug>/{temperature_c,door_status,power_w,stock_percent}`,
`store/<store_id>/env/{air_temp_c,humidity_pct,co2_ppm}`, `store/<store_id>/people/{in,out,occupancy}`,
`store/<store_id>/checkout/<lane>/{queue,avg_wait_s}`.

---

## Summary of picks

| Area | Pick | Twin fields |
|---|---|---|
| 1 Cold chain | Milesight TS302 + food-grade PT100 + door switch per cabinet. WS301 on the extra doors | `fixtures[*].temperature_c`, `door_status` |
| 2 Shelves | Pilot a shelf-camera service (Captana or ParallelDots) on top shelves. Aisle visits from CCTV/DeepStream or VS125 | `stock_percent`, `num_products`, `aisles[].visits_per_hour`, `zones[]` |
| 3 Environment | 2 x Milesight AM307 (NDIR CO2). AM308 on USB power if PM2.5 is wanted | `environment.air_temp_c`, `humidity_pct`, `co2_ppm` |
| 4 Power | Shelly Pro 3EM (mains, lighting, refrigeration boards) + Pro 4PM / CT101 per cabinet. Schneider EM6400NG if an Indian panel meter is required | `fixtures[*].power_w`, `store_lights.power_w`, `outdoor_lights.power_w` |
| 5 People / queues | Milesight VS125 at entrances. CCTV + DeepStream for heatmap and checkout queues | `store.customers`, `avg_time_in_store_min`, `visits_total`, `checkouts[].queue`, `avg_wait_s`, heatmap |
| 6 CV stack | DeepStream + PeopleNet (or RF-DETR S/M Apache-2.0) + nvtracker/ByteTrack. No AGPL YOLO without an Enterprise licence | (feeds area 5 and 2) |
| 7 Connectivity | Milesight UG65 IN865 with embedded LNS -> MQTT/TLS -> AWS IoT Core ap-south-1 -> SiteWise + twin bridge | all |

## Open items (could not verify)

- INR prices for every sensor except the UG65 gateway. Indian resellers for Milesight sensors, Shelly, Xovis,
  VusionGroup/Captana, ParallelDots and Hanshow.
- WPC ETA status of each radio device. Exact power / duty-cycle limits of the 2021 DoT 865-868 MHz rules.
- EM500-PT100 accuracy (vendor page gives none). Shelly Pro 4PM metering accuracy. Dragino LHT65N and ELSYS ERS CO2
  accuracy.
- Xovis PF-L accuracy, interfaces and queue specs (needs the PF-L technical datasheet).
- Counting accuracy of VS125/VS133 beyond the vendor's "99.8 %" claim (no independent test found).
- Shelf-camera accuracy: Captana and ParallelDots publish none. Hanshow says "up to 95 %" (marketing).
- Whether Shelly / Milesight devices can hold AWS IoT X.509 client certificates directly.
- Jetson Orin Nano price and streams-per-device for this pipeline.
- AWS IoT Core / SiteWise running cost for this store's message rate.
- DPDP Act (India) requirements for CCTV people analytics.
