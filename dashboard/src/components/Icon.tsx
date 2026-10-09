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

  // ---- store environment (readings)
  /** relative humidity: drop with a water-level wave */
  humidity: 'M12 3C9.2 6.7 6 10.4 6 14.2a6 6 0 0 0 12 0C18 10.4 14.8 6.7 12 3zM8.7 15.3c1.1-.9 2.3-.9 3.3 0s2.2.9 3.3 0',
  /** CO2: O=C=O molecule, drawn on the diagonal (two oxygen atoms double-bonded to a smaller carbon atom) */
  co2: 'M2.1 18.7a3.2 3.2 0 1 0 6.4 0 3.2 3.2 0 1 0-6.4 0zM9.2 12a2.8 2.8 0 1 0 5.6 0 2.8 2.8 0 1 0-5.6 0z'
    + 'M15.5 5.3a3.2 3.2 0 1 0 6.4 0 3.2 3.2 0 1 0-6.4 0zM8.33 17.65l2.95-2.95M6.35 15.67l2.95-2.95'
    + 'M17.65 8.33l-2.95 2.95M15.67 6.35l-2.95 2.95',
  /** people in the store: two people, one behind the other */
  people: 'M9 11.2a3.2 3.2 0 1 0 0-6.4 3.2 3.2 0 0 0 0 6.4zM3 20.5V19a4.5 4.5 0 0 1 4.5-4.5h3A4.5 4.5 0 0 1 15 19v1.5'
    + 'M15.5 4.9a3.2 3.2 0 0 1 0 6.2M18 14.7a4.5 4.5 0 0 1 3 4.3v1.5',
  /** store air in general: air streams */
  air: 'M3 8.5h10.5a2.75 2.75 0 1 0-2.75-2.75M3 12.5h15a3 3 0 1 1-3 3M3 16.5h6.5',

  // ---- incidents
  /** generic incident: warning beacon / siren */
  incident: 'M7 17v-5a5 5 0 0 1 10 0v5M5 17h14v3.5H5zM9.8 12a2.2 2.2 0 0 1 2.2-2.2'
    + 'M12 2v2M4.9 4.9l1.4 1.4M19.1 4.9l-1.4 1.4M2 12h2M20 12h2',
  /** fridge failure: fridge + lightning bolt */
  fridgeFail: 'M5 2.5h8a1 1 0 0 1 1 1v17a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1v-17a1 1 0 0 1 1-1zM4 9.5h10M7 5.2v1.8M7 12.5v3.5'
    + 'M20.5 3.5L17.3 10h4l-3.6 7.5',
  /** door left open: cabinet with its door swung open */
  doorOpen: 'M4 3h9v18H4zM4 9h9M4 15h9M13 3l7 2.6v12.8L13 21M15.6 11v2.6',
  /** ventilation failure: fan (housing, hub, three blades) with a slash */
  ventFail: {
    slash: true,
    d: 'M12 21.5a9.5 9.5 0 1 0 0-19 9.5 9.5 0 0 0 0 19zM12 13.4a1.4 1.4 0 1 0 0-2.8 1.4 1.4 0 0 0 0 2.8z'
      + 'M11.62 10.32C9.85 8.28 11.15 4.65 13.98 5.24C16.65 5.79 15.86 8.73 13.26 10.68'
      + 'M13.64 12.51C16.3 12 18.79 14.94 16.86 17.09C15.05 19.13 12.91 16.98 12.51 13.75'
      + 'M10.74 13.17C9.85 15.72 6.06 16.41 5.16 13.67C4.3 11.08 7.24 10.29 10.23 11.56',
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
  /** long checkout queue: three people in a row on a queue line */
  queue: 'M5 10.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM12 10.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 10.5a2 2 0 1 0 0-4 2 2 0 0 0 0 4z'
    + 'M2 16.5a3 3 0 0 1 6 0M9 16.5a3 3 0 0 1 6 0M16 16.5a3 3 0 0 1 6 0M2 20h20',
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
