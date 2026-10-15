/**
 * Proposed IoT sensors + computer-vision options for the store (page "IoT Sensors").
 *
 * STATUS: PLACEHOLDERS. Every `product` below is a generic sensor type, not a chosen device - real, researched
 * products (with source URLs) replace them later. Nothing here is installed: every value the dashboard shows today is
 * SIMULATED by the twin. `sensorType` = the payload schema the twin will read (docs/SENSOR_INGESTION.md,
 * data_sources.py SENSOR_TYPES); `feeds` = the TwinState field (dashboard/src/twin/types.ts) it will replace.
 */
import type { IconName } from '../components/Icon';

export type ProposalStatus = 'proposed';

/** Payload schemas of data_sources.py (SENSOR_TYPES) - keep both in step. */
export type SensorType =
  | 'fridge_temp' | 'door_contact' | 'shelf_stock' | 'air_quality' | 'power_meter' | 'people_counter'
  | 'queue_camera' | 'shelf_camera' | 'zone_counter';

/** TwinState fields a device can feed ("[]" = one entry per fixture / checkout / zone). */
export type TwinField =
  | 'fixtures[].temperature_c' | 'fixtures[].door_status' | 'fixtures[].stock_percent' | 'fixtures[].num_products'
  | 'fixtures[].power_w' | 'store_lights.power_w' | 'outdoor_lights.power_w'
  | 'environment.air_temp_c' | 'environment.humidity_pct' | 'environment.co2_ppm' | 'environment.people'
  | 'checkouts[].queue' | 'checkouts[].avg_wait_s' | 'zones[].visits_per_hour';

export interface Feed {
  field: TwinField;
  /** where the number shows on the dashboard, in plain words */
  shows: string;
}

export interface ProductRef {
  name: string;
  vendor: string | null;
  /** true = generic placeholder, not a researched product */
  placeholder: boolean;
}

export interface SensorPoint {
  id: string;
  title: string;
  /** where it goes in the store */
  placement: string;
  measures: string[];
  product: ProductRef;
  connectivity: string[];
  sensorType: SensorType;
  feeds: Feed[];
  status: ProposalStatus;
  /** product page / datasheet; null until the product is chosen */
  sourceUrl: string | null;
}

export interface SensorArea {
  id: string;
  title: string;
  icon: IconName;
  summary: string;
  points: SensorPoint[];
}

const PLACEHOLDER = (name: string): ProductRef => ({ name, vendor: null, placeholder: true });
const TBD_LINK = ['To be decided (e.g. Wi-Fi, LoRaWAN, Zigbee via a store gateway)'];

export const SENSOR_AREAS: SensorArea[] = [
  {
    id: 'cold-chain',
    title: 'Fridges & cold chain',
    icon: 'fridges',
    summary: 'Temperature and door state of every wall-fridge door, fridge, meat fridge and the vending machine.',
    points: [
      {
        id: 'fridge-temp',
        title: 'Fridge temperature probe',
        placement: 'One per wall-fridge door, fridge, meat fridge and vending machine',
        measures: ['Air temperature inside the unit (°C)'],
        product: PLACEHOLDER('Generic wireless temperature probe'),
        connectivity: TBD_LINK,
        sensorType: 'fridge_temp',
        feeds: [
          { field: 'fixtures[].temperature_c', shows: 'Fridges page temperatures, cabinet avg / min / max, temperature alerts' },
        ],
        status: 'proposed',
        sourceUrl: null,
      },
      {
        id: 'door-contact',
        title: 'Door contact sensor',
        placement: 'On each fridge door',
        measures: ['Door open / closed'],
        product: PLACEHOLDER('Generic magnetic door contact'),
        connectivity: TBD_LINK,
        sensorType: 'door_contact',
        feeds: [{ field: 'fixtures[].door_status', shows: 'Fridges page "Doors open", door-open alerts' }],
        status: 'proposed',
        sourceUrl: null,
      },
    ],
  },
  {
    id: 'shelves',
    title: 'Shelves',
    icon: 'shelves',
    summary: 'Stock level on the shelves - start with the top-performing shelves (the most visited aisles ranked on the Zones page).',
    points: [
      {
        id: 'shelf-stock',
        title: 'Shelf stock sensor',
        placement: 'Under the shelf boards of the top-performing shelves',
        measures: ['Weight on the shelf, converted to stock %'],
        product: PLACEHOLDER('Generic shelf weight sensor (load cell)'),
        connectivity: TBD_LINK,
        sensorType: 'shelf_stock',
        feeds: [
          { field: 'fixtures[].stock_percent', shows: 'Shelves page stock %, low-stock alerts' },
          { field: 'fixtures[].num_products', shows: 'Shelves page "Products"' },
        ],
        status: 'proposed',
        sourceUrl: null,
      },
    ],
  },
  {
    id: 'environment',
    title: 'Store environment',
    icon: 'air',
    summary: 'Air quality on the sales floor: CO₂, humidity and temperature, plus the bakery display temperature.',
    points: [
      {
        id: 'air-quality',
        title: 'Indoor air-quality sensor',
        placement: 'Sales floor, away from doors and fridges (one or more)',
        measures: ['CO₂ (ppm)', 'Relative humidity (%)', 'Air temperature (°C)'],
        product: PLACEHOLDER('Generic indoor CO₂ / humidity / temperature sensor'),
        connectivity: TBD_LINK,
        sensorType: 'air_quality',
        feeds: [
          { field: 'environment.co2_ppm', shows: 'Environment page CO₂ card + chart, CO₂ alerts' },
          { field: 'environment.humidity_pct', shows: 'Environment page humidity card + chart, humidity alerts' },
          { field: 'environment.air_temp_c', shows: 'Environment page air temperature card + chart, Overview climate card' },
        ],
        status: 'proposed',
        sourceUrl: null,
      },
      {
        id: 'bakery-temp',
        title: 'Bakery display temperature probe',
        placement: 'Inside each bakery counter',
        measures: ['Display temperature (°C)'],
        product: PLACEHOLDER('Generic wireless temperature probe'),
        connectivity: TBD_LINK,
        sensorType: 'fridge_temp',
        feeds: [{ field: 'fixtures[].temperature_c', shows: 'Environment page bakery temperatures, bakery alerts' }],
        status: 'proposed',
        sourceUrl: null,
      },
    ],
  },
  {
    id: 'power',
    title: 'Power consumption',
    icon: 'power',
    summary: 'Electricity used by refrigeration, the store lights and the outdoor lights.',
    points: [
      {
        id: 'fixture-power',
        title: 'Fixture power meter',
        placement: 'On the supply of each fridge group, bakery counter and vending machine',
        measures: ['Power (W)'],
        product: PLACEHOLDER('Generic sub-meter / smart plug with power metering'),
        connectivity: TBD_LINK,
        sensorType: 'power_meter',
        feeds: [{ field: 'fixtures[].power_w', shows: 'Fridges page power per unit, "Power by group", total power' }],
        status: 'proposed',
        sourceUrl: null,
      },
      {
        id: 'lighting-power',
        title: 'Lighting circuit meter',
        placement: 'In the distribution board: store-lights circuit and outdoor-lights circuit',
        measures: ['Power (W)'],
        product: PLACEHOLDER('Generic DIN-rail energy meter'),
        connectivity: TBD_LINK,
        sensorType: 'power_meter',
        feeds: [
          { field: 'store_lights.power_w', shows: 'Lighting card "Power now", lighting power chart' },
          { field: 'outdoor_lights.power_w', shows: 'Outdoor lights power, total power chart' },
        ],
        status: 'proposed',
        sourceUrl: null,
      },
    ],
  },
  {
    id: 'people',
    title: 'Customer counting & flow',
    icon: 'people',
    summary: 'How many people are in the store right now. Flow between zones comes from cameras (see Computer vision).',
    points: [
      {
        id: 'people-counter',
        title: 'Entrance people counter',
        placement: 'Above the entrance / exit',
        measures: ['People in and out → people inside now'],
        product: PLACEHOLDER('Generic overhead entrance people counter'),
        connectivity: TBD_LINK,
        sensorType: 'people_counter',
        feeds: [{ field: 'environment.people', shows: 'People in the store (Environment page), input of the CO₂ model' }],
        status: 'proposed',
        sourceUrl: null,
      },
    ],
  },
];

/** Camera-based alternatives (video analysed on site; only counts / percentages are sent to the twin). */
export interface VisionOption {
  id: string;
  title: string;
  icon: IconName;
  what: string;
  placement: string;
  product: ProductRef;
  sensorType: SensorType;
  feeds: Feed[];
  /** sensor on this page it could replace or complement */
  alternativeTo: string;
  status: ProposalStatus;
  sourceUrl: string | null;
}

export const VISION_OPTIONS: VisionOption[] = [
  {
    id: 'cv-people',
    title: 'People counting & flow',
    icon: 'people',
    what: 'Counts shoppers per zone and how long they stay - the same numbers the simulated shoppers produce for the heatmap today.',
    placement: 'Ceiling cameras covering the aisles, fridges, produce, bakery and checkouts',
    product: PLACEHOLDER('Generic ceiling camera + on-site video analytics'),
    sensorType: 'zone_counter',
    feeds: [
      { field: 'zones[].visits_per_hour', shows: 'Zones page visits per hour, most visited aisles' },
      { field: 'environment.people', shows: 'People in the store' },
    ],
    alternativeTo: 'Entrance people counter',
    status: 'proposed',
    sourceUrl: null,
  },
  {
    id: 'cv-shelf',
    title: 'Shelf out-of-stock detection',
    icon: 'lowStock',
    what: 'Spots empty shelf space and estimates the stock level of a shelf from images.',
    placement: 'Cameras facing the top-performing shelves',
    product: PLACEHOLDER('Generic shelf-facing camera + on-site image analysis'),
    sensorType: 'shelf_camera',
    feeds: [{ field: 'fixtures[].stock_percent', shows: 'Shelves page stock %, low-stock alerts' }],
    alternativeTo: 'Shelf stock sensor',
    status: 'proposed',
    sourceUrl: null,
  },
  {
    id: 'cv-queue',
    title: 'Queue length at checkouts',
    icon: 'queue',
    what: 'Counts the people waiting at each checkout and the average wait.',
    placement: 'One camera view per checkout lane',
    product: PLACEHOLDER('Generic camera + on-site queue analytics'),
    sensorType: 'queue_camera',
    feeds: [
      { field: 'checkouts[].queue', shows: 'Checkouts page queue per counter, long-queue alerts' },
      { field: 'checkouts[].avg_wait_s', shows: 'Checkouts page average wait' },
    ],
    alternativeTo: '-',
    status: 'proposed',
    sourceUrl: null,
  },
];
