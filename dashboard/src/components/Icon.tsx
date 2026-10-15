import { useId } from 'react';

/**
 * Small line icons (24 x 24, stroke currentColor, 1.8 wide, round caps / joins, no fill), drawn by hand for this
 * dashboard. One string = the `d` of one <path>. `{ d, slash: true }` = a "failed / off" icon: the shape gets a gap
 * cut along the diagonal and the slash is drawn on top (reads cleaner than a slash crossing the lines).
 */
type IconDef = string | { d: string; slash: true };

const SLASH = 'M3 3l18 18';

const PATHS = {
  // ---- navigation / UI (unchanged)
  overview: 'M3 3h8v8H3zM13 3h8v5h-8zM13 10h8v11h-8zM3 13h8v8H3z',
  shelves: 'M4 3v18M20 3v18M4 8h16M4 14h16M4 20h16M7 5.5h3M12 11h4M7 17h5',
  fridges: 'M6 2h12a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1zM5 10h14M8 5v2M8 13v4',
  checkouts: 'M3 4h2l2.5 11h11L21 7H7M9 20a1 1 0 1 0 0-2 1 1 0 0 0 0 2zM18 20a1 1 0 1 0 0-2 1 1 0 0 0 0 2z',
  zones: 'M3 6l6-3 6 3 6-3v15l-6 3-6-3-6 3zM9 3v15M15 6v15',
  camera: 'M3 7h4l2-3h6l2 3h4v13H3zM12 17a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  sun: 'M12 17a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM12 1v2M12 21v2M4.2 4.2l1.4 1.4M18.4 18.4l1.4 1.4M1 12h2M21 12h2M4.2 19.8l1.4-1.4M18.4 5.6l1.4-1.4',
  reset: 'M4 4v6h6M4.5 15a8 8 0 1 0 1.9-8.3L4 10',
  glow: 'M12 2v3M12 19v3M4.2 4.2l2.1 2.1M17.7 17.7l2.1 2.1M2 12h3M19 12h3M4.2 19.8l2.1-2.1M17.7 6.3l2.1-2.1M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8z',
  alert: 'M12 3l10 18H2zM12 10v5M12 18v.5',
  target: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM12 1v4M12 19v4M1 12h4M19 12h4',
  close: 'M6 6l12 12M18 6L6 18',
  search: 'M10.5 18a7.5 7.5 0 1 0 0-15 7.5 7.5 0 0 0 0 15zM16 16l5 5',
  chevron: 'M9 6l6 6-6 6',
  menu: 'M4 6h16M4 12h16M4 18h16',
  climate: 'M10 14.5V4a2 2 0 1 1 4 0v10.5a4 4 0 1 1-4 0zM12 17.5v-6M17 5h3M17 9h3M17 13h2',
  bell: 'M6 16V11a6 6 0 1 1 12 0v5l2 2H4zM10 21h4',
  bellOff: 'M6 16V11a6 6 0 0 1 9.5-4.9M18 11v5l2 2H4M10 21h4M3 3l18 18',
  /** store lights: pendant ceiling lamp (cord, shade, bulb) with light falling down */
  lamp: 'M12 2v5M5.5 13.5a6.5 6.5 0 0 1 13 0zM10 13.5a2 2 0 0 0 4 0M12 18.5v3M7.6 17.6l-1.5 2.6M16.4 17.6l1.5 2.6',
  /** save the current view as a camera: camera body with a plus */
  cameraSave: 'M2 9h3l1.8-2.7h4.4L13 9h3v11H2zM9 17.7a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4zM19.5 2.5v6M16.5 5.5h6',

  /** IoT sensors page: sensor node sending radio waves to both sides */
  sensor: 'M12 13.5a1.5 1.5 0 1 0 0-3 1.5 1.5 0 0 0 0 3zM8.5 8.5a5 5 0 0 0 0 7M15.5 8.5a5 5 0 0 1 0 7'
    + 'M5.6 5.6a9 9 0 0 0 0 12.8M18.4 5.6a9 9 0 0 1 0 12.8',
  /** computer vision: eye inside camera-frame corners */
  vision: 'M3 8V5a2 2 0 0 1 2-2h3M16 3h3a2 2 0 0 1 2 2v3M21 16v3a2 2 0 0 1-2 2h-3M8 21H5a2 2 0 0 1-2-2v-3'
    + 'M6.5 12c1.5-2.6 3.3-4 5.5-4s4 1.4 5.5 4c-1.5 2.6-3.3 4-5.5 4s-4-1.4-5.5-4zM12 13.4a1.4 1.4 0 1 0 0-2.8 1.4 1.4 0 0 0 0 2.8z',
  /** "How it works" page: i in a circle */
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v5.5M12 7.5v.5',
  /** electrical power: lightning bolt */
  power: 'M13 2L4.5 13.5H11L10 22l8.5-11.5H12z',
  /** cloud deployment */
  cloud: 'M7 19a4.5 4.5 0 0 1-.6-8.96 6 6 0 0 1 11.4-1.5A5.25 5.25 0 0 1 17.25 19z',

  // ---- store environment (readings)
  /** relative humidity: drop with a water-level wave */
  humidity: 'M12 3C9.2 6.7 6 10.4 6 14.2a6 6 0 0 0 12 0C18 10.4 14.8 6.7 12 3zM8.7 15.3c1.1-.9 2.3-.9 3.3 0s2.2.9 3.3 0',
  /** CO2: the letters C O with a subscript 2 */
  co2: 'M7.8 6.2A3.4 5 0 1 0 7.8 13.8M13.4 5a3.4 5 0 1 0 0 10 3.4 5 0 1 0 0-10zM18.4 15.4a1.6 1.6 0 1 1 2.9 .9L18.4 19.6h3.3',
  /** people in the store: two people, one behind the other */
  people: 'M9 11.2a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4zM3 20.5V19a4.5 4.5 0 0 1 4.5-4.5h3A4.5 4.5 0 0 1 15 19v1.5'
    + 'M15.5 4.9a3.2 3.2 0 0 1 0 6.2M18 14.7a4.5 4.5 0 0 1 3 4.3v1.5',
  /** store air in general: air streams */
  air: 'M3 8.5h10.5a2.75 2.75 0 1 0-2.75-2.75M3 12.5h15a3 3 0 1 1-3 3M3 16.5h6.5',

  // ---- incidents
  /** generic incident: warning beacon / siren */
  incident: 'M7 17v-5a5 5 0 0 1 10 0v5M5 17h14v3.5H5zM9.8 12a2.2 2.2 0 0 1 2.2-2.2'
    + 'M12 2v2M4.9 4.9l1.4 1.4M19.1 4.9l-1.4 1.4M2 12h2M20 12h2',
  /** fridge failure: fridge + warning mark */
  fridgeFail: 'M5 2h8a1 1 0 0 1 1 1v18a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1zM4 10h10M7 5v2M7 13v4M19.5 4v10M19.5 18.5v.5',
  /** door left open: fridge body (as 'fridges') with its door swung open */
  doorOpen: 'M6 2h8v20H6a1 1 0 0 1-1-1V3a1 1 0 0 1 1-1zM5 10h9M14 2l6 2.5v15L14 22M17.6 10.5v3',
  /** ventilation failure: three-blade fan (no housing) with a slash */
  ventFail: {
    slash: true,
    d: 'M14.45 11.73C16.99 9.61 21.24 10.75 20.31 14.23C19.38 17.7 15.13 16.56 13.99 13.46'
      + 'M11.01 14.26C11.58 17.52 8.46 20.63 5.92 18.08C3.37 15.54 6.48 12.42 9.74 12.99'
      + 'M10.54 10.01C7.44 8.87 6.3 4.62 9.77 3.69C13.25 2.76 14.39 7.01 12.27 9.55',
  },
  /** AC (cooling) failure: snowflake with a slash */
  acFail: {
    slash: true,
    d: 'M12 3.5v17M4.64 7.75l14.72 8.5M4.64 16.25l14.72-8.5'
      + 'M10.33 19.39L12 17.4l1.67 1.99M13.67 4.61L12 6.6l-1.67-1.99'
      + 'M17.57 17.14l-.89-2.44 2.56-.45M6.43 6.86l.89 2.44-2.56.45'
      + 'M4.76 14.25l2.56.45-.89 2.44M19.24 9.75l-2.56-.45.89-2.44',
  },

  // ---- alert kinds
  /** low stock: box + down arrow */
  lowStock: 'M3 9h11v11H3zM3 9l1.8-4h7.4L14 9M6.5 13h4M19 5v13M16.8 15.8L19 18l2.2-2.2',
  /** fixture temperature out of range: thermometer + exclamation mark */
  tempAlert: 'M7 14.5V4a2 2 0 1 1 4 0v10.5a4 4 0 1 1-4 0zM9 17.5v-6M18 4v9M18 17.5v.5',
  /** long checkout queue: three people in single file (front one whole, the ones behind partly hidden), arrow = the
   * queue moves to the front (left) */
  queue: 'M20.5 3.5H4M6 1.8L4 3.5l2 1.7'
    + 'M7 13.6a2.8 2.8 0 1 0 0-5.6 2.8 2.8 0 0 0 0 5.6zM2.5 21v-.8a4.5 4.5 0 0 1 9 0v.8'
    + 'M12.6 8.3a2.6 2.6 0 0 1 0 5M14 16.3a4.2 4.2 0 0 1 2.5 3.8V21'
    + 'M17.6 8.6a2.4 2.4 0 0 1 0 4.6M19 16.4a3.8 3.8 0 0 1 2.3 3.6V21',
} satisfies Record<string, IconDef>;

export type IconName = keyof typeof PATHS;
export const ICON_NAMES = Object.keys(PATHS) as IconName[];

/** Status colour of an icon: none = inherit the text colour; neutral = secondary text; ok / warn / crit = status
 * colours (green / amber / red); brand = Pranatree yellow (active / selected navigation only). */
export type IconTone = 'neutral' | 'ok' | 'warn' | 'crit' | 'brand';
export const ICON_TONES: IconTone[] = ['neutral', 'ok', 'warn', 'crit', 'brand'];

interface Props {
  name: IconName;
  size?: number;
  className?: string;
  tone?: IconTone;
}

/** Decorative icon (aria-hidden): always keep a text label / value next to it - the icon never carries status alone. */
export function Icon({ name, size = 20, className, tone }: Props) {
  const def: IconDef = PATHS[name];
  const maskId = `icon-cut-${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`;
  const cls = ['icon', tone ? `icon-tone-${tone}` : '', className ?? ''].filter(Boolean).join(' ');
  return (
    <svg
      className={cls}
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
      focusable="false"
    >
      {typeof def === 'string' ? (
        <path d={def} />
      ) : (
        <>
          <mask id={maskId} maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24">
            <rect width="24" height="24" fill="#fff" stroke="none" />
            <path d={SLASH} stroke="#000" strokeWidth={4.2} />
          </mask>
          <path d={def.d} mask={`url(#${maskId})`} />
          <path d={SLASH} />
        </>
      )}
    </svg>
  );
}
