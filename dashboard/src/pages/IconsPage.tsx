import { Icon, ICON_NAMES, ICON_TONES, type IconName, type IconTone } from '../components/Icon';

/** What each icon means and where it is used. A Record over IconName: a new icon without an entry fails the build. */
const INFO: Record<IconName, { meaning: string; used: string; group: 'ui' | 'environment' | 'incident' | 'alert' }> = {
  overview: { group: 'ui', meaning: 'Overview page', used: 'Page menu' },
  shelves: { group: 'ui', meaning: 'Shelves page', used: 'Page menu' },
  fridges: { group: 'ui', meaning: 'Fridges page', used: 'Page menu' },
  checkouts: { group: 'ui', meaning: 'Checkouts page', used: 'Page menu' },
  zones: { group: 'ui', meaning: 'Zones page', used: 'Page menu' },
  camera: { group: 'ui', meaning: 'Camera view', used: 'Twin toolbar' },
  sun: { group: 'ui', meaning: 'Lighting (sun)', used: 'Twin toolbar' },
  reset: { group: 'ui', meaning: 'Reset / back to normal', used: 'Twin toolbar, Incident menu (reset)' },
  glow: { group: 'ui', meaning: 'Fixture glow', used: 'Twin toolbar' },
  alert: { group: 'ui', meaning: 'Generic warning (kept for compatibility)', used: '-' },
  target: { group: 'ui', meaning: 'Show in the twin', used: 'Alert list, toasts, selected card' },
  close: { group: 'ui', meaning: 'Close / dismiss', used: 'Toasts, selected card' },
  search: { group: 'ui', meaning: 'Search', used: 'Shelves page' },
  chevron: { group: 'ui', meaning: 'Open / go to', used: 'KPI cards' },
  menu: { group: 'ui', meaning: 'Menu', used: '-' },
  sensor: { group: 'ui', meaning: 'IoT sensors (sensor node sending radio waves)', used: 'Page menu (IoT Sensors)' },
  vision: { group: 'ui', meaning: 'Computer vision (eye in a camera frame)', used: 'IoT Sensors page (Computer vision tab), How it works' },
  info: { group: 'ui', meaning: 'How it works / explanation', used: 'Header (How it works)' },
  power: { group: 'environment', meaning: 'Electrical power (lightning bolt)', used: 'IoT Sensors page (power consumption)' },
  cloud: { group: 'ui', meaning: 'Cloud deployment', used: 'How it works' },
  climate: { group: 'environment', meaning: 'Air temperature (thermometer with scale)', used: 'Page menu (Environment), air temperature card / chart / alert' },
  bell: { group: 'ui', meaning: 'Alert sound on', used: 'Header' },
  bellOff: { group: 'ui', meaning: 'Alert sound muted', used: 'Header' },
  lamp: { group: 'ui', meaning: 'Store lights (pendant ceiling lamp)', used: 'Twin toolbar (Store lights dimmer), Lighting card' },
  cameraSave: { group: 'ui', meaning: 'Save the current view as a camera', used: 'Twin toolbar (camera menu)' },
  humidity: { group: 'environment', meaning: 'Relative humidity (drop with water level)', used: 'Humidity card / chart, humidity alert + toast' },
  co2: { group: 'environment', meaning: 'CO₂ concentration (letters C O ₂)', used: 'CO₂ card / chart, CO₂ alert + toast' },
  people: { group: 'environment', meaning: 'People in the store', used: 'Environment page header' },
  air: { group: 'environment', meaning: 'Store air in general (air streams)', used: 'Fallback for a store-air alert without a reading' },
  incident: { group: 'incident', meaning: 'Incident (warning beacon)', used: 'Incident toolbar button + menu head, Environment incident banner' },
  fridgeFail: { group: 'incident', meaning: 'Fridge failure (fridge + warning mark)', used: 'Incident menu, running incidents' },
  doorOpen: { group: 'incident', meaning: 'Fridge door left open', used: 'Incident menu, running incidents, door-open alert + toast' },
  ventFail: { group: 'incident', meaning: 'Ventilation failure (fan off)', used: 'Incident menu, running incidents' },
  acFail: { group: 'incident', meaning: 'AC failure (cooling off)', used: 'Incident menu, running incidents' },
  lowStock: { group: 'alert', meaning: 'Low stock (box, level going down)', used: 'Low-stock alert' },
  tempAlert: { group: 'alert', meaning: 'Fixture temperature out of range (fridge / vending / bakery)', used: 'Temperature alert + toast' },
  queue: { group: 'alert', meaning: 'Long checkout queue (people one behind the other, moving to the front)', used: 'Queue alert' },
};

const GROUPS: { key: (typeof INFO)[IconName]['group']; title: string }[] = [
  { key: 'environment', title: 'Store environment' },
  { key: 'incident', title: 'Incidents' },
  { key: 'alert', title: 'Alert types' },
  { key: 'ui', title: 'Navigation + UI (existing)' },
];
const SIZES = [16, 20, 24, 32];
const TONES: (IconTone | undefined)[] = [undefined, ...ICON_TONES];

function Swatches({ name }: { name: IconName }) {
  return (
    <div className="ic-swatches">
      {TONES.map((t) => (
        <div key={t ?? 'inherit'} className="ic-tone">
          {SIZES.map((s) => <Icon key={s} name={name} size={s} tone={t} />)}
        </div>
      ))}
    </div>
  );
}

/** #/icons?names=a,b: chosen icons at small sizes (14 / 16 / 20 px) in neutral / warn / crit on a panel - for
 * enlarged legibility checks of screenshots. */
function Legibility({ names }: { names: IconName[] }) {
  const tones: IconTone[] = ['neutral', 'warn', 'crit'];
  return (
    <div className="ic-legibility">
      {names.filter((n) => n in INFO).map((n) => (
        <div key={n} className="ic-leg-row">
          <code className="ic-leg-name">{n}</code>
          {tones.map((t) => (
            <span key={t} className="ic-leg-tone">
              {[14, 16, 20].map((s) => <Icon key={s} name={n} size={s} tone={t} />)}
            </span>
          ))}
        </div>
      ))}
    </div>
  );
}

/** Icon catalog (#/icons, not in the menu): every icon at 16 / 20 / 24 / 32 px in every tone, on the page
 * background and on a panel, plus next to text to check the baseline. */
export function IconsPage() {
  // optional group filter for screenshots: #/icons?incident
  const only = window.location.hash.split('?')[1];
  const groups = GROUPS.filter((g) => !only || g.key === only);
  if (only?.startsWith('names=')) return <Legibility names={only.slice(6).split(',') as IconName[]} />;
  return (
    <section className="panel page-panel icons-page">
      <header className="page-head">
        <div>
          <h2 className="panel-title">Icon catalog</h2>
          <div className="panel-sub">
            {ICON_NAMES.length} icons · sizes {SIZES.join(' / ')} px · tones per block, left to right:
            <b> inherit</b> (text colour), {ICON_TONES.map((t) => <span key={t}> · <span className={`icon-tone-${t}`}>{t}</span></span>)}
          </div>
        </div>
      </header>
      <div className="page-scroll">
        {groups.map((g) => (
          <div key={g.key}>
            <h3 className="subhead">{g.title}</h3>
            <div className="ic-head">
              <span>Icon</span><span>Top: page background · bottom: panel</span><span>With text</span>
            </div>
            {ICON_NAMES.filter((n) => INFO[n].group === g.key).map((n) => (
              <div key={n} className="ic-row">
                <div className="ic-info">
                  <code className="ic-name">{n}</code>
                  <span className="ic-meaning">{INFO[n].meaning}</span>
                  <span className="ic-used">Used: {INFO[n].used}</span>
                </div>
                <div className="ic-blocks">
                  <div className="ic-bg ic-bg-page"><Swatches name={n} /></div>
                  <div className="ic-bg ic-bg-panel"><Swatches name={n} /></div>
                </div>
                <div className="ic-text">
                  <span className="ic-inline"><Icon name={n} size={16} />Label 16</span>
                  <span className="ic-inline ic-inline-sm"><Icon name={n} size={14} tone="warn" />Warning 14</span>
                  <span className="ic-inline ic-inline-lg"><Icon name={n} size={20} tone="crit" />Critical 20</span>
                </div>
              </div>
            ))}
          </div>
        ))}
      </div>
    </section>
  );
}
