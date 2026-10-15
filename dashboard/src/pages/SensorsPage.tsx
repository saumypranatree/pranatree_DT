import { useRef } from 'react';
import { Icon } from '../components/Icon';
import { routeHref, useHashSub } from '../hooks/useHashRoute';
import {
  EDGE_HARDWARE, INDIA_NOTE, RESEARCH_DATE, SENSOR_AREAS, VISION_CAVEATS, VISION_PICK, VISION_STACK, VISION_USES,
  type DeviceOption, type Feed, type SensorArea, type SourceLink, type Verification, type VisionComponent, type VisionUse,
} from '../data/sensors';

const TABS = [
  { sub: '', label: 'Sensors', icon: 'sensor' },
  { sub: 'vision', label: 'Computer vision', icon: 'vision' },
] as const;

const VERIFY_TEXT: Record<Verification, string> = { validated: 'Validated', partial: 'Partially verified' };
const VERIFY_TITLE: Record<Verification, string> = {
  validated: 'Specs read on the vendor\'s own product page, datasheet or official documentation',
  partial: 'Some values come from the vendor page, others could not be confirmed (named on the card)',
};

/** Proposed IoT sensors per store area and computer-vision options (#/sensors/vision), from the research shortlist in
 * data/sensors.ts. Nothing is installed yet: every value in the twin is SIMULATED today. */
export function SensorsPage() {
  const sub = useHashSub();
  const vision = sub === 'vision';
  const devices = SENSOR_AREAS.reduce((n, a) => n + a.options.length, 0);

  return (
    <section className="panel page-panel sensors-page">
      <header className="page-head">
        <div>
          <h2 className="panel-title">IoT sensors</h2>
          <div className="panel-sub">
            Proposed sensor plan · {devices} devices in {SENSOR_AREAS.length} areas · {VISION_USES.length} camera uses ·{' '}
            <span className="tone-text-warn">values in the twin are SIMULATED today</span>
          </div>
        </div>
        <nav className="seg-tabs" aria-label="Sensors or computer vision">
          {TABS.map((t) => {
            const on = (t.sub === 'vision') === vision;
            return (
              <a key={t.label} href={routeHref('sensors', t.sub || undefined)} className={`seg-tab ${on ? 'on' : ''}`} aria-current={on ? 'page' : undefined}>
                <Icon name={t.icon} size={16} />{t.label}
              </a>
            );
          })}
        </nav>
      </header>

      <div className="page-scroll">
        <div className="sensor-notice" role="note">
          <Icon name="info" size={18} tone="brand" />
          <div>
            <b>Proposed - values in the twin are SIMULATED.</b> No sensor or camera is connected yet. Devices come from a
            research shortlist ({RESEARCH_DATE}); each card shows whether its specs were <b>validated</b> on the vendor's
            own page or only <b>partially verified</b>, with the source. Not a purchase order. How real data gets in:{' '}
            <a href={routeHref('how')}>How it works</a>.
          </div>
        </div>
        {vision ? <VisionTab /> : <SensorTab />}
      </div>
    </section>
  );
}

/* ------------------------------------------------------------------ sensors tab */
function SensorTab() {
  const refs = useRef<Record<string, HTMLElement | null>>({});
  return (
    <>
      <div className="area-jump" aria-label="Jump to area">
        {SENSOR_AREAS.map((a) => (
          <button key={a.id} type="button" className="area-chip" onClick={() => refs.current[a.id]?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>
            <Icon name={a.icon} size={16} tone="neutral" />{a.title}
          </button>
        ))}
      </div>
      <p className="india-note"><b>India:</b> {INDIA_NOTE}</p>
      {SENSOR_AREAS.map((a) => <AreaSection key={a.id} area={a} sectionRef={(el) => { refs.current[a.id] = el; }} />)}
    </>
  );
}

function AreaSection({ area, sectionRef }: { area: SensorArea; sectionRef: (el: HTMLElement | null) => void }) {
  const picks = area.options.filter((o) => o.pick);
  const alts = area.options.filter((o) => !o.pick);
  return (
    <section className="sensor-area" ref={sectionRef} aria-labelledby={`area-${area.id}`}>
      <h3 className="subhead" id={`area-${area.id}`}>
        <span className="subhead-icon"><Icon name={area.icon} size={18} tone="brand" /></span>{area.title}
        <span className="subhead-note">{area.summary}</span>
      </h3>
      <div className="pick-box">
        <div className="pick-kicker"><span className="status-tag tag-brand">Recommended</span><span className="status-tag tag-muted">Proposed</span></div>
        <p className="pick-headline">{area.pick.headline}</p>
        <p className="pick-why">{area.pick.why}</p>
        {area.feeds.length > 0 && <Feeds feeds={area.feeds} />}
        <Caveats items={area.caveats} />
      </div>
      <div className="sensor-grid">
        {picks.map((o) => <DeviceCard key={o.id} d={o} />)}
      </div>
      {alts.length > 0 && (
        <details className="alts">
          <summary>Alternatives ({alts.length}) <span className="muted-inline">- {alts.map((o) => o.model.split(' (')[0]).join(', ')}</span></summary>
          <div className="sensor-grid">
            {alts.map((o) => <DeviceCard key={o.id} d={o} />)}
          </div>
        </details>
      )}
    </section>
  );
}

function DeviceCard({ d }: { d: DeviceOption }) {
  return (
    <article className={`sensor-card ${d.pick ? 'is-pick' : ''}`}>
      <header className="sensor-head">
        <div className="sensor-name">
          <span className="sensor-vendor">{d.vendor}</span>
          <h4 className="sensor-title">{d.model}</h4>
        </div>
        <VerifyTag v={d.verification} />
      </header>
      <p className="sensor-what">{d.role}</p>
      <dl className="sensor-facts">
        {d.measures !== '-' && <div><dt>Measures</dt><dd>{d.measures}</dd></div>}
        <div><dt>Specs</dt><dd><ul className="spec-list">{d.specs.map((s) => <li key={s}>{s}</li>)}</ul></dd></div>
        <div><dt>Link</dt><dd>{d.connectivity}</dd></div>
        {d.power && <div><dt>Power</dt><dd>{d.power}</dd></div>}
        {d.india && <div><dt>India</dt><dd>{d.india}</dd></div>}
        {d.notVerified && d.notVerified.length > 0 && <div><dt>Not verified</dt><dd className="tone-text-warn">{d.notVerified.join(' · ')}</dd></div>}
        {d.sensorType && <div><dt>Payload</dt><dd><code>{d.sensorType}</code></dd></div>}
      </dl>
      <Sources sources={d.sources} />
    </article>
  );
}

/* ------------------------------------------------------------------ computer vision tab */
function VisionTab() {
  const picks = VISION_STACK.filter((c) => c.advice === 'pick');
  const others = VISION_STACK.filter((c) => c.advice !== 'pick');
  return (
    <>
      <p className="vision-intro">
        Cameras with on-site video analysis can measure what the simulated shoppers produce today: flow, heatmap, queues and
        empty shelf space. Only the results - counts, percentages, anonymous positions - are sent to the twin, in the same
        format as a sensor.
      </p>
      <div className="sensor-grid">
        {VISION_USES.map((v) => <UseCard key={v.id} v={v} />)}
      </div>

      <h3 className="subhead"><span className="subhead-icon"><Icon name="vision" size={18} tone="brand" /></span>Software stack</h3>
      <div className="pick-box">
        <div className="pick-kicker"><span className="status-tag tag-brand">Recommended</span><span className="status-tag tag-muted">Proposed</span></div>
        <p className="pick-headline">{VISION_PICK.headline}</p>
        <p className="pick-why">{VISION_PICK.why}</p>
        <Caveats items={VISION_CAVEATS} />
        <p className="pick-why">
          {EDGE_HARDWARE.text} <a href={EDGE_HARDWARE.url} target="_blank" rel="noreferrer">{EDGE_HARDWARE.label}</a>
        </p>
      </div>
      <div className="sensor-grid">
        {picks.map((c) => <ComponentCard key={c.id} c={c} />)}
      </div>
      <details className="alts">
        <summary>Other models and tools ({others.length}) <span className="muted-inline">- licences checked</span></summary>
        <div className="sensor-grid">
          {others.map((c) => <ComponentCard key={c.id} c={c} />)}
        </div>
      </details>
    </>
  );
}

function UseCard({ v }: { v: VisionUse }) {
  return (
    <article className="sensor-card is-pick">
      <header className="sensor-head">
        <h4 className="sensor-title"><Icon name={v.icon} size={18} tone="brand" />{v.title}</h4>
        <span className="status-tag tag-muted">Proposed</span>
      </header>
      <p className="sensor-what">{v.what}</p>
      <dl className="sensor-facts">
        <div><dt>How</dt><dd>{v.how}</dd></div>
        <div><dt>Payload</dt><dd><code>{v.sensorType}</code></dd></div>
      </dl>
      <Feeds feeds={v.feeds} />
    </article>
  );
}

function ComponentCard({ c }: { c: VisionComponent }) {
  return (
    <article className={`sensor-card ${c.advice === 'pick' ? 'is-pick' : ''} ${c.advice === 'avoid' ? 'is-avoid' : ''}`}>
      <header className="sensor-head">
        <div className="sensor-name">
          <span className="sensor-vendor">{c.owner}</span>
          <h4 className="sensor-title">{c.name}</h4>
        </div>
        <span className="tag-stack">
          {c.advice === 'avoid' && <span className="status-tag tag-crit">Avoid without licence</span>}
          <VerifyTag v={c.verification} />
        </span>
      </header>
      <p className="sensor-what">{c.use}</p>
      <dl className="sensor-facts">
        <div><dt>Licence</dt><dd className={c.advice === 'avoid' ? 'tone-text-warn' : undefined}>{c.licence}</dd></div>
        {c.note && <div><dt>Note</dt><dd>{c.note}</dd></div>}
      </dl>
      <Sources sources={c.sources} />
    </article>
  );
}

/* ------------------------------------------------------------------ shared bits */
function VerifyTag({ v }: { v: Verification }) {
  return <span className={`status-tag ${v === 'validated' ? 'tag-ok' : 'tag-warn'}`} title={VERIFY_TITLE[v]}>{VERIFY_TEXT[v]}</span>;
}

function Caveats({ items }: { items: string[] }) {
  if (!items.length) return null;
  return (
    <ul className="caveats">
      {items.map((t) => <li key={t}><Icon name="alert" size={14} tone="warn" /><span>{t}</span></li>)}
    </ul>
  );
}

function Feeds({ feeds }: { feeds: Feed[] }) {
  return (
    <div className="sensor-feeds">
      <div className="sensor-feeds-head">Feeds on the dashboard <span className="sim-tag">Simulated today</span></div>
      <ul>
        {feeds.map((f) => (
          <li key={f.field + f.shows}>
            <span className="feed-shows">{f.shows}</span>
            <code className="feed-field">{f.field}</code>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Sources({ sources }: { sources: SourceLink[] }) {
  return (
    <footer className="sensor-source">
      Source:{' '}
      {sources.map((s, i) => (
        <span key={s.url}>{i > 0 && ' · '}<a href={s.url} target="_blank" rel="noreferrer">{s.label}</a></span>
      ))}
    </footer>
  );
}
