/**
 * Proposed IoT sensors + computer vision for the store (page "IoT Sensors", #/sensors and #/sensors/vision).
 *
 * Source: docs/research/IOT_SENSORS.md (research shortlist, 2026-10-15). Only items marked VALIDATED or PARTIAL there
 * are listed (UNVERIFIED and discontinued items are left out); `verification` + `sources` carry that status and the
 * cited page. Specs are copied from the doc - do not add numbers that are not in it. Prices are left out on purpose.
 * Status of the whole plan: PROPOSED - nothing is installed, every value in the twin is SIMULATED today.
 * `sensorType` = payload schema the twin will read (docs/SENSOR_INGESTION.md, data_sources.py SENSOR_TYPES);
 * `feeds` = TwinState fields (dashboard/src/twin/types.ts) the readings replace.
 */
import type { IconName } from '../components/Icon';

export type ProposalStatus = 'proposed';
/** research label: VALIDATED = specs read on the vendor's own page; PARTIAL = some values only from resellers */
export type Verification = 'validated' | 'partial';

/** Payload schemas of data_sources.py (SENSOR_TYPES) - keep both in step. */
export type SensorType =
  | 'fridge_temp' | 'door_contact' | 'shelf_stock' | 'air_quality' | 'power_meter' | 'people_counter'
  | 'queue_camera' | 'shelf_camera' | 'zone_counter';

/** TwinState fields a device can feed ("[]" = one entry per fixture / checkout / zone / aisle). */
export type TwinField =
  | 'fixtures[].temperature_c' | 'fixtures[].door_status' | 'fixtures[].stock_percent' | 'fixtures[].num_products'
  | 'fixtures[].power_w' | 'store_lights.power_w' | 'outdoor_lights.power_w'
  | 'environment.air_temp_c' | 'environment.humidity_pct' | 'environment.co2_ppm' | 'environment.people'
  | 'store.customers' | 'store.visits_total' | 'store.avg_time_in_store_min' | 'store.avg_stop_s'
  | 'checkouts[].queue' | 'checkouts[].avg_wait_s' | 'zones[].visits_per_hour' | 'aisles[].visits_per_hour'
  | 'heatmap layer';

export interface Feed {
  field: TwinField;
  /** where the number shows on the dashboard, in plain words */
  shows: string;
}

export interface SourceLink { label: string; url: string; }

export interface DeviceOption {
  id: string;
  vendor: string;
  model: string;
  /** what it does in this store */
  role: string;
  measures: string;
  /** key facts as published by the vendor (see `verification`) */
  specs: string[];
  connectivity: string;
  power?: string;
  /** values the research could NOT confirm (named, never guessed) */
  notVerified?: string[];
  /** India: only when the research found something */
  india?: string;
  verification: Verification;
  sources: SourceLink[];
  sensorType?: SensorType;
  /** part of the recommended setup (shown first); false = alternative */
  pick: boolean;
}

export interface SensorArea {
  id: string;
  title: string;
  icon: IconName;
  summary: string;
  pick: { headline: string; why: string };
  feeds: Feed[];
  caveats: string[];
  options: DeviceOption[];
}

const MS = 'Milesight';
const RESEARCH_DOC = 'docs/research/IOT_SENSORS.md';
export const RESEARCH_DATE = '2026-10-15';
export { RESEARCH_DOC };

export const SENSOR_AREAS: SensorArea[] = [
  {
    id: 'cold-chain',
    title: 'Fridges & cold chain',
    icon: 'fridges',
    summary: 'Product temperature and door state of the wall-fridge cabinets, meat fridges and vending machine.',
    pick: {
      headline: 'Milesight TS302 + food-grade PT100 probe + door switch per cabinet; WS301 door contact on the other doors',
      why: 'The vendor publishes EN12830, HACCP-oriented alarms, ±0.4 °C probe accuracy and an IN865 (India) variant, and '
        + 'one LoRaWAN gateway covers the store. The probe sits among the products, so it reads product temperature rather '
        + 'than short air spikes when a door opens.',
    },
    feeds: [
      { field: 'fixtures[].temperature_c', shows: 'Fridges page temperatures, cabinet avg / min / max, temperature alerts' },
      { field: 'fixtures[].door_status', shows: 'Fridges page "Doors open", door-open alerts (one contact per door)' },
    ],
    caveats: [
      'Order IN865 (865-867 MHz) variants only and ask the vendor / importer for the WPC Equipment Type Approval of each radio device.',
      'TS302 / WS301 alarms are the real version of the twin\'s simulated "fridge failure" and "door open" incidents.',
    ],
    options: [
      {
        id: 'ts302', vendor: MS, model: 'TS302 / TS301 + SP11 PT100 probe + SS21 door switch', pick: true,
        role: 'One per cabinet, meat fridge and vending machine: product temperature + door',
        measures: 'Probe temperature, door open / closed (TS302: 1 probe + 1 door switch, or 2 probes)',
        specs: ['Food-grade PT100: -40..125 °C, ±0.4 °C', 'LCD, threshold alarms, 10,000-record local storage, EN12830 listed', 'Door switch gap max 3 cm', 'IP65'],
        connectivity: 'LoRaWAN Class A, IN865 band listed', power: '2 x 4000 mAh ER18505 or USB-C; >5.2 yr at SF7, 10-min interval (lab, EU868)',
        verification: 'validated', sensorType: 'fridge_temp',
        sources: [{ label: 'milesight.com TS30x', url: 'https://www.milesight.com/iot/product/lorawan-sensor/ts30x' }],
      },
      {
        id: 'ws301', vendor: MS, model: 'WS301 door contact', pick: true,
        role: 'On the other 4 doors of each 5-door wall cabinet (drop if one door state per cabinet is enough)',
        measures: 'Door open / closed, tamper',
        specs: ['Gap 10-15 mm', 'Operating -20..+60 °C', 'IP20: mount on the outside of the door frame, not inside the cabinet'],
        connectivity: 'LoRaWAN, IN865 listed', power: '1200 mAh ER14250; ~6.8 yr at SF7, 30 triggers / day (EU868)',
        verification: 'validated', sensorType: 'door_contact',
        sources: [{ label: 'milesight.com WS301', url: 'https://www.milesight.com/iot/product/lorawan-sensor/ws301' }],
      },
      {
        id: 'em300-mcs', vendor: MS, model: 'EM300-MCS', pick: false,
        role: 'Door contact + air temperature / humidity in one unit',
        measures: 'Door contact, air temperature, relative humidity',
        specs: ['Temp ±0.3 °C (0..70 °C), ±0.6 °C (-30..0 °C)', 'RH ±3 % (10-90 %)', 'Gap 20-30 mm', 'IP67'],
        connectivity: 'LoRaWAN, IN865 listed', power: '4000 mAh ER18505 (8000 mAh option)',
        verification: 'validated', sensorType: 'door_contact',
        sources: [{ label: 'milesight.com EM300-MCS', url: 'https://www.milesight.com/iot/product/lorawan-sensor/em300-mcs' }],
      },
      {
        id: 'em500-pt100', vendor: MS, model: 'EM500-PT100 (T050 / T200)', pick: false,
        role: 'PT100 probe for deep-freeze ranges',
        measures: 'PT100 probe temperature',
        specs: ['T050: -200..50 °C, T200: -50..200 °C', 'Resolution 0.1 °C, 3-wire', 'IP67'],
        connectivity: 'LoRaWAN, IN865 listed', power: '19000 mAh ER34615, up to 10 yr (10 min, lab)',
        notVerified: ['Accuracy (not on the vendor page)'],
        verification: 'partial', sensorType: 'fridge_temp',
        sources: [{ label: 'milesight.com EM500-PT100', url: 'https://www.milesight.com/iot/product/lorawan-sensor/em500-pt100' }],
      },
    ],
  },
  {
    id: 'shelves',
    title: 'Shelves',
    icon: 'shelves',
    summary: 'Stock level on the top-performing shelves (the top aisles on the Zones page) and shopper visits per aisle.',
    pick: {
      headline: 'Pilot one shelf-camera service (Captana or ParallelDots) on the top-performing shelves; aisle visits from CCTV analytics or VS125',
      why: 'Shelf cameras need no shelf rebuild and also give planogram data. Load-cell shelving has no verifiable public spec, '
        + 'so it is not recommended. The alternative is a self-built model on the store\'s own CCTV, trained on client-owned images.',
    },
    feeds: [
      { field: 'fixtures[].stock_percent', shows: 'Shelves page stock %, low-stock alerts' },
      { field: 'fixtures[].num_products', shows: 'Shelves page "Products"' },
      { field: 'aisles[].visits_per_hour', shows: 'Zones page top aisles (footfall half of the rank)' },
      { field: 'zones[].visits_per_hour', shows: 'Zones page visits per hour' },
    ],
    caveats: [
      'Electronic shelf labels show prices only - they do not measure stock.',
      'The public SKU-110K shelf dataset is academic / non-commercial only: it cannot be used to train a model for a client product.',
      'Captana and ParallelDots publish no detection accuracy figure.',
    ],
    options: [
      {
        id: 'captana', vendor: 'VusionGroup / Panasonic', model: 'Captana with ShelfEye shelf camera', pick: true,
        role: 'Out-of-stock and planogram checks on the top-performing shelves',
        measures: 'Out-of-stock, planogram compliance, facing validation, real-time stockout alerts',
        specs: ['12 MP with AI autofocus', 'Up to 250 products per camera', 'Battery with motion sensor'],
        connectivity: 'V:IoT low-power protocol to Vusion Cloud (NFC / Wi-Fi setup)',
        notVerified: ['Shelf length per camera (vendor page says both 3 m and 5 m)'],
        verification: 'partial', sensorType: 'shelf_camera',
        sources: [{ label: 'Panasonic Captana', url: 'https://eu.connect.panasonic.com/de/en/products/supply-chain-solutions/captana' }],
      },
      {
        id: 'shelfwatch', vendor: 'ParallelDots', model: 'ShelfWatch Camera', pick: true,
        role: 'Alternative shelf-camera service for the pilot',
        measures: 'On-shelf availability, share of shelf, planogram compliance, misplaced SKUs',
        specs: ['13 MP', 'Images sync to the cloud for AI analysis'],
        connectivity: 'Wi-Fi 5, BT 5.1', power: '3600 mAh rechargeable',
        notVerified: ['Accuracy (none published)', 'Battery runtime'],
        verification: 'partial', sensorType: 'shelf_camera',
        sources: [{ label: 'paralleldots.com shelf camera', url: 'https://www.paralleldots.com/paralleldots-shelf-camera' }],
      },
      {
        id: 'vs125-aisle', vendor: MS, model: 'VS125 stereo counter over aisle ends', pick: false,
        role: 'Visits and dwell per aisle where no CCTV covers the aisle',
        measures: 'Up to 4 regions with dwell time, 4 counting lines, heat map',
        specs: ['"99.8 %" accuracy (vendor claim)', 'Mount 2.2-6 m'],
        connectivity: 'Ethernet PoE / LTE; MQTT(s), HTTP(s)', power: 'PoE 802.3af, ~5-7 W',
        verification: 'validated', sensorType: 'zone_counter',
        sources: [{ label: 'milesight.com VS125', url: 'https://www.milesight.com/iot/product/lorawan-sensor/vs125' }],
      },
    ],
  },
  {
    id: 'environment',
    title: 'Store environment',
    icon: 'air',
    summary: 'Air on the sales floor: CO₂, humidity and temperature (PM2.5 optional).',
    pick: {
      headline: '2 x Milesight AM307 on the sales floor (near the entrance and at the back); 1 x AM308 on USB power if PM2.5 is wanted',
      why: 'True NDIR CO₂ at ±(30 ppm + 3 %), years on battery, the same LoRaWAN gateway as the fridges and an IN865 variant. '
        + 'The twin models one sensor for the whole floor, so the two readings are averaged (or the nearer one is used).',
    },
    feeds: [
      { field: 'environment.co2_ppm', shows: 'Environment page CO₂ card + chart, CO₂ alerts' },
      { field: 'environment.humidity_pct', shows: 'Environment page humidity card + chart, humidity alerts' },
      { field: 'environment.air_temp_c', shows: 'Environment page air temperature, Overview climate card' },
    ],
    caveats: [
      'PM2.5 and TVOC have no field in the twin yet - showing them needs a contract change on both sides.',
      'With real readings the "ventilation failure" / "AC failure" demo incidents become real alarms when the same thresholds are crossed.',
    ],
    options: [
      {
        id: 'am307', vendor: MS, model: 'AM307', pick: true,
        role: 'Store air sensor (2 units)',
        measures: 'Temperature, RH, CO₂ (NDIR), TVOC, pressure, light, PIR; 4.2" E-ink display',
        specs: ['Temp ±0.2 °C (0..60 °C)', 'RH ±2 %', 'CO₂ 400-5000 ppm ±(30 ppm + 3 %)', 'IP30'],
        connectivity: 'LoRaWAN, IN865 listed', power: '4 x 2700 mAh ER14505 or USB-C; ~3.9 yr at SF7, 10 min (lab, EU868)',
        verification: 'validated', sensorType: 'air_quality',
        sources: [{ label: 'milesight.com AM300 series', url: 'https://www.milesight.com/iot/product/lorawan-sensor/am319' }],
      },
      {
        id: 'am308', vendor: MS, model: 'AM308', pick: true,
        role: 'Optional: adds PM2.5 / PM10 (use USB-C power)',
        measures: 'AM307 set + PM2.5 / PM10 (laser scattering)',
        specs: ['PM 0-1000 µg/m³, ±10 µg/m³ (0-100)', 'Battery only ~1.3 yr at SF7 - use USB-C power'],
        connectivity: 'LoRaWAN, IN865 listed',
        verification: 'validated', sensorType: 'air_quality',
        sources: [{ label: 'milesight.com AM300 series', url: 'https://www.milesight.com/iot/product/lorawan-sensor/am319' }],
      },
      {
        id: 'am319', vendor: MS, model: 'AM319', pick: false,
        role: 'Wider gas set, mains powered',
        measures: 'Temp, RH, CO₂ (photoacoustic, not classic NDIR), PM2.5 / PM10, TVOC, HCHO or O₃, pressure, PIR',
        specs: ['CO₂ 400-2000 ppm ±(50 ppm + 5 %)'],
        connectivity: 'LoRaWAN Class A / C', power: 'USB-C only',
        verification: 'validated', sensorType: 'air_quality',
        sources: [{ label: 'milesight.com AM319', url: 'https://www.milesight.com/iot/product/lorawan-sensor/am319' }],
      },
      {
        id: 'scd41', vendor: 'Sensirion', model: 'SCD41 module (DIY build with an ESP32, Wi-Fi / MQTT)', pick: false,
        role: 'Component for a self-built sensor - not a finished product',
        measures: 'CO₂ (photoacoustic NDIR), temperature, RH',
        specs: ['CO₂ 400-5000 ppm (best row ±50 ppm ±2.5 % m.v.)', 'Temp ±0.8 °C typ, RH ±6 % typ'],
        connectivity: 'I²C (component)', power: '2.4-5.5 V, 15 mA avg',
        verification: 'validated', sensorType: 'air_quality',
        sources: [{ label: 'sensirion.com SCD41', url: 'https://sensirion.com/products/catalog/SCD41' }],
      },
    ],
  },
  {
    id: 'power',
    title: 'Power consumption',
    icon: 'power',
    summary: 'Electricity of the store mains, the lighting and refrigeration boards and each fridge circuit.',
    pick: {
      headline: 'Shelly Pro 3EM on the mains and on the lighting and refrigeration boards; Pro 4PM channels (or CT101 clamps) per cabinet circuit',
      why: 'Real kW (not just amps) over Ethernet + MQTT straight to AWS IoT Core, with no gateway. If an Indian-sourced, '
        + 'panel-mount Modbus meter is required, use the Schneider EM6400NG behind a Modbus-to-MQTT gateway.',
    },
    feeds: [
      { field: 'fixtures[].power_w', shows: 'Fridges page power per unit, "Power by group", total power' },
      { field: 'store_lights.power_w', shows: 'Lighting card "Power now", lighting power chart' },
      { field: 'outdoor_lights.power_w', shows: 'Outdoor lights power, total power chart' },
    ],
    caveats: [
      'CT101 measures current only: power = 230 V x current x an assumed power factor, so its watts are an ESTIMATE and must be shown as one.',
    ],
    options: [
      {
        id: 'shelly-pro-3em', vendor: 'Shelly', model: 'Shelly Pro 3EM (3 x 120 A CTs included)', pick: true,
        role: 'Mains, lighting board, refrigeration board',
        measures: 'Voltage, current, power, energy per phase + neutral current',
        specs: ['Class B (active energy)', 'V ±1 %, I ±1 % (2-120 A), ±5 % (0-1 A)', '45 days of 1-minute data on the device', 'DIN rail'],
        connectivity: 'Ethernet, Wi-Fi, BT 4.2; MQTT, HTTP, WebSocket (TLS)', power: '100-260 VAC, <3 W',
        verification: 'validated', sensorType: 'power_meter',
        sources: [{ label: 'kb.shelly.cloud Pro 3EM', url: 'https://kb.shelly.cloud/knowledge-base/shelly-pro-3em' }],
      },
      {
        id: 'shelly-pro-4pm', vendor: 'Shelly', model: 'Shelly Pro 4PM V2', pick: true,
        role: 'One refrigeration circuit per channel (4 metered channels)',
        measures: 'Per-channel voltage, current, power',
        specs: ['16 A per channel, 40 A total'],
        connectivity: 'Ethernet, Wi-Fi, BT; MQTT', power: '110-240 VAC, <4 W',
        notVerified: ['Metering accuracy (not on the vendor page)'],
        verification: 'partial', sensorType: 'power_meter',
        sources: [{ label: 'kb.shelly.cloud Pro 4PM V2', url: 'https://kb.shelly.cloud/knowledge-base/shelly-pro-4pm-v2' }],
      },
      {
        id: 'ct101', vendor: MS, model: 'CT101 (100 A) / CT103 (250 A) / CT105 (500 A)', pick: false,
        role: 'Clamp-on, where rewiring is not allowed - current only (power is an estimate)',
        measures: 'Current only (RMS + accumulated)',
        specs: ['±1 % above 5 A, ±3 % at or below 5 A', 'CT101 minimum reporting current 1.5 A', 'IP30'],
        connectivity: 'LoRaWAN (+ MQTT via the gateway)', power: 'Self-powered from the measured conductor (or USB-C), 12 h backup',
        verification: 'validated', sensorType: 'power_meter',
        sources: [{ label: 'milesight.com CT10x', url: 'https://www.milesight.com/iot/product/lorawan-sensor/ct10x' }],
      },
      {
        id: 'em6400ng', vendor: 'Schneider Electric', model: 'Conzerv EM6400NG / NG+ panel meter', pick: false,
        role: 'Indian-sourced panel-mount meter (behind a Modbus-to-MQTT gateway)',
        measures: '3-phase instrumentation, energy, THD up to the 15th harmonic',
        specs: ['Class 1.0 or Class 0.2 variants (per product titles)'],
        connectivity: 'RS485',
        notVerified: ['Modbus on the product page', 'CT input and register details'],
        india: 'Listed on Schneider Electric\'s India e-shop',
        verification: 'partial', sensorType: 'power_meter',
        sources: [
          { label: 'se.com/in METSEEM6400NGRSCL1', url: 'https://www.se.com/in/en/product/METSEEM6400NGRSCL1/' },
          { label: 'eshop.se.com/in Class 0.2', url: 'https://eshop.se.com/in/em6400ng-conzerv-power-and-energy-meter-inst-pulse-rs485-thd-15th-har-class-0-2.html' },
        ],
      },
    ],
  },
  {
    id: 'people',
    title: 'Customer counting & flow',
    icon: 'people',
    summary: 'People in the store, time in store and checkout queues. Heatmap and queues come from camera analytics (see Computer vision).',
    pick: {
      headline: 'Milesight VS125 at the entrance(s) for the in / out count; CCTV + DeepStream analytics for heatmap, aisle visits and checkout queues',
      why: 'A dedicated stereo counter with staff exclusion is the robust way to count customers (in minus out). The heatmap '
        + 'and per-checkout queues need floor positions, which only full-area tracking gives.',
    },
    feeds: [
      { field: 'store.customers', shows: 'Overview "Customers in store", Checkouts page "In store"' },
      { field: 'environment.people', shows: 'People in the store (Environment page), input of the CO₂ model' },
      { field: 'store.avg_time_in_store_min', shows: 'Overview "Avg time in store" (from enter / exit times)' },
      { field: 'checkouts[].queue', shows: 'Checkouts page queue per counter, long-queue alerts' },
    ],
    caveats: [
      'The "99.8 %" counting accuracy is a vendor claim; no independent test was found.',
      'Xovis full-area tracking is the commercial alternative to video analytics, but its numeric specs must first be confirmed from the datasheet.',
    ],
    options: [
      {
        id: 'vs125', vendor: MS, model: 'VS125 AI stereo-vision counter', pick: true,
        role: 'Entrance in / out count',
        measures: 'In / out (4 lines, U-turn filter), 4 regions with dwell, heat map, staff exclusion, children / adult',
        specs: ['"99.8 %" (vendor claim)', 'Mount 2.2-6 m, 101° x 70° field of view', 'Up to 16 units stitched'],
        connectivity: 'Ethernet PoE, LTE variant; MQTT(s), HTTP(s), webhooks; no LoRaWAN', power: 'PoE 802.3af, ~5.1-6.9 W',
        verification: 'validated', sensorType: 'people_counter',
        sources: [{ label: 'milesight.com VS125', url: 'https://www.milesight.com/iot/product/lorawan-sensor/vs125' }],
      },
      {
        id: 'vs133', vendor: MS, model: 'VS133 / VS135 AI ToF counter', pick: false,
        role: 'Counting without an RGB image (time-of-flight)',
        measures: 'In / out, 4 regions + dwell, staff detection, heat maps',
        specs: ['"99.8 %" (vendor claim)', 'VS133 mount ≤3.5 m, VS135 high ceiling ≤6.5 m', '940 nm ToF, no RGB image'],
        connectivity: 'Ethernet PoE, LTE, Wi-Fi HaLow, LoRaWAN variant; MQTT(s), HTTP(s)', power: 'PoE+ 802.3at',
        verification: 'validated', sensorType: 'people_counter',
        sources: [{ label: 'milesight.com VS133', url: 'https://www.milesight.com/iot/product/lorawan-sensor/vs133' }],
      },
      {
        id: 'xovis', vendor: 'Xovis', model: 'PF-L 3D sensor (+ SPIDER for queues)', pick: false,
        role: 'Full-area tracking and queues without video analytics',
        measures: 'Counting, large-area tracking, occupancy, dwell, queues (SPIDER), staff exclusion',
        specs: ['Mount 2-6 m'],
        connectivity: 'Not verified',
        notVerified: ['Accuracy', 'Interfaces (MQTT)', 'Queue specs'],
        verification: 'partial', sensorType: 'people_counter',
        sources: [
          { label: 'xovis.com PF-series', url: 'https://www.xovis.com/technology/sensor/pf-series' },
          { label: 'xovis.com retail', url: 'https://www.xovis.com/solutions/retail' },
        ],
      },
    ],
  },
  {
    id: 'connectivity',
    title: 'Connectivity & cloud',
    icon: 'cloud',
    summary: 'How the readings reach the twin: one LoRaWAN gateway in the store, AWS IoT Core in Mumbai (ap-south-1).',
    pick: {
      headline: 'One Milesight UG65 (IN865, PoE) with its built-in network server → MQTT/TLS → AWS IoT Core ap-south-1 → twin bridge',
      why: 'The gateway decodes all LoRaWAN sensors above (TS302, WS301, AM307 / AM308, CT101). Wired devices (Shelly meters, '
        + 'VS125 counters, the video-analytics box) publish MQTT on the store network to a small edge bridge (Mosquitto or AWS '
        + 'IoT Greengrass) that forwards to AWS IoT Core with X.509 certificates.',
    },
    feeds: [],
    caveats: [
      'AWS IoT Core for LoRaWAN is not available in ap-south-1 (Mumbai) and does not support the Indian IN865 band, so the LoRaWAN network server runs on the gateway (Milesight UG65) and the gateway sends MQTT/TLS to AWS IoT Core ap-south-1.',
      'Whether one UG65 covers the whole building is not verified (vendor range figures are outdoor) - do a site RF survey before ordering.',
      'Whether each Wi-Fi / Ethernet device can hold AWS X.509 client certificates directly is not verified - use the edge bridge if not.',
    ],
    options: [
      {
        id: 'ug65', vendor: MS, model: 'UG65 indoor LoRaWAN gateway', pick: true,
        role: 'Gateway + embedded network server + payload decoders for the Milesight sensors',
        measures: '-',
        specs: ['8 channels, IN865 band', 'LoRaWAN 1.0 / 1.0.2 Class A / B / C', 'Integrations: MQTT(s), HTTP(s), BACnet, Modbus TCP', 'IP65, 2.9 W typ'],
        connectivity: 'GbE (PoE 802.3af) / Wi-Fi / optional 4G backhaul',
        india: 'Indian reseller lists the IN865 variant',
        verification: 'validated',
        sources: [{ label: 'milesight.com UG65', url: 'https://www.milesight.com/iot/product/lorawan-gateway/ug65' }],
      },
      {
        id: 'aws-iot-core', vendor: 'AWS', model: 'AWS IoT Core (ap-south-1, Mumbai)', pick: true,
        role: 'MQTT broker for all devices and gateways',
        measures: '-',
        specs: ['Endpoint data-ats.iot.ap-south-1.amazonaws.com', 'MQTT on 8883 (X.509) or 443 with ALPN x-amzn-mqtt-ca', 'TLS 1.2 / 1.3'],
        connectivity: 'MQTT over TLS',
        verification: 'validated',
        sources: [
          { label: 'AWS IoT Core endpoints', url: 'https://docs.aws.amazon.com/general/latest/gr/iot-core.html' },
          { label: 'AWS IoT protocols', url: 'https://docs.aws.amazon.com/iot/latest/developerguide/protocols.html' },
        ],
      },
      {
        id: 'sitewise', vendor: 'AWS', model: 'AWS IoT SiteWise (ap-south-1)', pick: false,
        role: 'History, asset models (store → cabinet → sensor), metrics and alarms',
        measures: '-',
        specs: ['Endpoint iotsitewise.ap-south-1.amazonaws.com', 'Ingest from IoT Core rules (MQTT) or API'],
        connectivity: 'AWS service',
        verification: 'validated',
        sources: [
          { label: 'SiteWise endpoints', url: 'https://docs.aws.amazon.com/general/latest/gr/iot-sitewise.html' },
          { label: 'What is SiteWise', url: 'https://docs.aws.amazon.com/iot-sitewise/latest/userguide/what-is-sitewise.html' },
        ],
      },
    ],
  },
];

/** India radio note shown once on the page (research doc, "Things to check for India"). */
export const INDIA_NOTE = 'India uses the IN865 LoRaWAN band (865-867 MHz). Order IN865 variants only and ask for the WPC '
  + 'Equipment Type Approval (ETA) of each radio device. Sensors on 868 / 915 MHz radios (e.g. Disruptive Technologies) are '
  + 'not suitable for India unless the vendor confirms an India-legal variant.';

/* ------------------------------------------------------------------ computer vision */

/** What the cameras would measure (use cases), with the recommended way to do it. */
export interface VisionUse {
  id: string;
  title: string;
  icon: IconName;
  what: string;
  how: string;
  sensorType: SensorType;
  feeds: Feed[];
}

export const VISION_USES: VisionUse[] = [
  {
    id: 'cv-people',
    title: 'People counting, flow & heatmap',
    icon: 'people',
    what: 'Tracks shoppers on the existing CCTV: people in the store, visits and dwell per zone / aisle, floor positions for the heatmap.',
    how: 'DeepStream + PeopleNet + tracker, with regions per aisle and zone (nvdsanalytics). Entrance count from the VS125.',
    sensorType: 'zone_counter',
    feeds: [
      { field: 'zones[].visits_per_hour', shows: 'Zones page visits per hour' },
      { field: 'aisles[].visits_per_hour', shows: 'Zones page top aisles (footfall half of the rank)' },
      { field: 'store.avg_stop_s', shows: 'Zones / Checkouts page "Avg stop"' },
      { field: 'heatmap layer', shows: 'Heatmap in the 3D twin (track positions mapped to the store floor)' },
    ],
  },
  {
    id: 'cv-shelf',
    title: 'Shelf out-of-stock',
    icon: 'lowStock',
    what: 'Spots empty shelf space and estimates the stock of a shelf from images.',
    how: 'Buy a shelf-camera service (Captana or ParallelDots, see Sensors → Shelves) or train RF-DETR on client-owned images.',
    sensorType: 'shelf_camera',
    feeds: [{ field: 'fixtures[].stock_percent', shows: 'Shelves page stock %, low-stock alerts' }],
  },
  {
    id: 'cv-queue',
    title: 'Checkout queue length',
    icon: 'queue',
    what: 'Counts the people waiting at each checkout lane and their average wait.',
    how: 'One region per checkout lane in the same DeepStream pipeline (occupancy + dwell per region).',
    sensorType: 'queue_camera',
    feeds: [
      { field: 'checkouts[].queue', shows: 'Checkouts page queue per counter, long-queue alerts' },
      { field: 'checkouts[].avg_wait_s', shows: 'Checkouts page average wait' },
    ],
  },
];

export const VISION_PICK = {
  headline: 'DeepStream + PeopleNet (or a fine-tuned RF-DETR S / M) + nvtracker or ByteTrack, with regions per checkout lane and aisle, publishing over MQTT',
  why: 'Every component has a licence that allows a closed-source client product. Video is analysed on site; only counts '
    + 'and anonymous track coordinates go to AWS, never video.',
};

export interface VisionComponent {
  id: string;
  name: string;
  owner: string;
  use: string;
  licence: string;
  note?: string;
  verification: Verification;
  /** 'avoid' = listed only to warn (licence) */
  advice: 'pick' | 'option' | 'avoid';
  sources: SourceLink[];
}

export const VISION_STACK: VisionComponent[] = [
  {
    id: 'deepstream', name: 'DeepStream SDK 9.1', owner: 'NVIDIA', advice: 'pick', verification: 'validated',
    use: 'Video pipeline: decode, detect, track, analytics (regions, line crossing, direction), message broker (MQTT, Kafka, AMQP)',
    licence: 'DeepStream EULA (sample-apps repo licence: check)',
    sources: [
      { label: 'DeepStream overview', url: 'https://docs.nvidia.com/metropolis/deepstream/dev-guide/text/DS_Overview.html' },
      { label: 'nvdsanalytics', url: 'https://docs.nvidia.com/metropolis/deepstream/dev-guide/text/DS_plugin_gst-nvdsanalytics.html' },
    ],
  },
  {
    id: 'peoplenet', name: 'PeopleNet', owner: 'NVIDIA (NGC / TAO)', advice: 'pick', verification: 'validated',
    use: 'Person / bag / face detection',
    licence: 'NVIDIA Open Model License - commercial use allowed with a "Licensed by NVIDIA Corporation" notice',
    note: 'Runs with TAO, DeepStream or TensorRT',
    sources: [
      { label: 'NGC PeopleNet', url: 'https://catalog.ngc.nvidia.com/orgs/nvidia/teams/tao/models/peoplenet' },
      { label: 'NVIDIA Open Model License', url: 'https://www.nvidia.com/en-us/agreements/enterprise-software/nvidia-open-model-license/' },
    ],
  },
  {
    id: 'rf-detr', name: 'RF-DETR Nano / Small / Medium / Large', owner: 'Roboflow', advice: 'option', verification: 'validated',
    use: 'Detection, fine-tuned for persons, products, shelf gaps',
    licence: 'Apache-2.0 for N / S / M / L (other sizes and rfdetr_plus: PML 1.0)',
    sources: [{ label: 'github.com/roboflow/rf-detr', url: 'https://github.com/roboflow/rf-detr' }],
  },
  {
    id: 'bytetrack', name: 'ByteTrack', owner: 'ifzhang', advice: 'option', verification: 'validated',
    use: 'Multi-object tracking (IDs for time in store and dwell)', licence: 'MIT',
    sources: [{ label: 'github.com/ifzhang/ByteTrack', url: 'https://github.com/ifzhang/ByteTrack' }],
  },
  {
    id: 'supervision', name: 'supervision', owner: 'Roboflow', advice: 'option', verification: 'validated',
    use: 'Zones, line counters, heatmaps, tracking glue (Python)', licence: 'MIT',
    sources: [{ label: 'github.com/roboflow/supervision', url: 'https://github.com/roboflow/supervision' }],
  },
  {
    id: 'yolox', name: 'YOLOX', owner: 'Megvii', advice: 'option', verification: 'validated',
    use: 'Detection', licence: 'Apache-2.0 (licence checked only)',
    sources: [{ label: 'github.com/Megvii-BaseDetection/YOLOX', url: 'https://github.com/Megvii-BaseDetection/YOLOX' }],
  },
  {
    id: 'rt-detr', name: 'RT-DETR (original repo)', owner: 'lyuwenyu', advice: 'option', verification: 'validated',
    use: 'Detection', licence: 'Apache-2.0 (licence checked only)',
    sources: [{ label: 'github.com/lyuwenyu/RT-DETR', url: 'https://github.com/lyuwenyu/RT-DETR' }],
  },
  {
    id: 'ultralytics', name: 'Ultralytics YOLO', owner: 'Ultralytics', advice: 'avoid', verification: 'validated',
    use: 'Detection / tracking',
    licence: 'AGPL-3.0 - a closed-source commercial product or SaaS needs a paid Ultralytics Enterprise licence',
    sources: [{ label: 'ultralytics.com/license', url: 'https://www.ultralytics.com/license' }],
  },
];

export const VISION_CAVEATS = [
  'Ultralytics YOLO is AGPL-3.0: avoid it unless the client buys the Ultralytics Enterprise licence (commercial licence needed).',
  'The SKU-110K shelf dataset is academic / non-commercial only: never train a client model on it.',
  'Privacy: run inference on site and send only counts and anonymous track coordinates to AWS, never video. India\'s DPDP Act obligations for CCTV analytics were not researched - get a legal review.',
  'How many camera streams one edge device (e.g. Jetson Orin Nano Super) can run for this pipeline is not verified - benchmark on the client\'s cameras.',
];

export const EDGE_HARDWARE: SourceLink & { text: string } = {
  label: 'nvidia.com Jetson Orin Nano Super',
  url: 'https://www.nvidia.com/en-us/autonomous-machines/embedded-systems/jetson-orin/nano-super-developer-kit/',
  text: 'Edge hardware reference: Jetson Orin Nano Super Developer Kit - 67 INT8 TOPS, 8 GB LPDDR5, 7-25 W.',
};
