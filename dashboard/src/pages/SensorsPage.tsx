import { useRef } from 'react';
import { Icon } from '../components/Icon';
import { routeHref, useHashSub } from '../hooks/useHashRoute';
import { SENSOR_AREAS, VISION_OPTIONS, type Feed, type ProductRef, type SensorArea, type SensorPoint, type VisionOption } from '../data/sensors';

const TABS = [
  { sub: '', label: 'Sensors', icon: 'sensor' },
  { sub: 'vision', label: 'Computer vision', icon: 'vision' },
] as const;

/** Proposed IoT sensors per store area (data/sensors.ts) and camera / computer-vision alternatives (#/sensors/vision).
 * Nothing here is installed yet: the page says which dashboard numbers each device would feed - all simulated today. */
export function SensorsPage() {
  const sub = useHashSub();
  const vision = sub === 'vision';
  const points = SENSOR_AREAS.reduce((n, a) => n + a.points.length, 0);
  const placeholders = [...SENSOR_AREAS.flatMap((a) => a.points), ...VISION_OPTIONS].filter((p) => p.product.placeholder).length;

  return (
    <section className="panel page-panel sensors-page">
      <header className="page-head">
        <div>
          <h2 className="panel-title">IoT sensors</h2>
          <div className="panel-sub">
            Proposed sensor plan · {points} sensor types in {SENSOR_AREAS.length} areas · {VISION_OPTIONS.length} camera options ·{' '}
            <span className="tone-text-warn">all dashboard values are SIMULATED today</span>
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
            <b>Status: proposed.</b> No sensor or camera is connected yet - every number on this dashboard comes from the
            twin's simulation.{' '}
            {placeholders > 0 && <>The products shown are <b>generic placeholders</b>; researched products with sources follow. </>}
            How real data will get in: <a href={routeHref('how')}>How it works</a>.
          </div>
        </div>
        {vision ? <VisionList /> : <SensorList />}
      </div>
    </section>
  );
}

function SensorList() {
  const refs = useRef<Record<string, HTMLElement | null>>({});
  return (
    <>
      <div className="area-jump" aria-label="Jump to area">
        {SENSOR_AREAS.map((a) => (
          <button key={a.id} type="button" className="area-chip" onClick={() => refs.current[a.id]?.scrollIntoView({ behavior: 'smooth', block: 'start' })}>
            <Icon name={a.icon} size={16} tone="neutral" />{a.title}<span className="area-count">{a.points.length}</span>
          </button>
        ))}
      </div>
      {SENSOR_AREAS.map((a) => <AreaSection key={a.id} area={a} sectionRef={(el) => { refs.current[a.id] = el; }} />)}
    </>
  );
}

function AreaSection({ area, sectionRef }: { area: SensorArea; sectionRef: (el: HTMLElement | null) => void }) {
  return (
    <section className="sensor-area" ref={sectionRef} aria-labelledby={`area-${area.id}`}>
      <h3 className="subhead" id={`area-${area.id}`}>
        <span className="subhead-icon"><Icon name={area.icon} size={18} tone="brand" /></span>{area.title}
        <span className="subhead-note">{area.summary}</span>
      </h3>
      <div className="sensor-grid">
        {area.points.map((p) => <SensorCard key={p.id} p={p} />)}
      </div>
    </section>
  );
}

function SensorCard({ p }: { p: SensorPoint }) {
  return (
    <article className="sensor-card">
      <header className="sensor-head">
        <h4 className="sensor-title">{p.title}</h4>
        <span className="status-tag tag-muted">Proposed</span>
      </header>
      <dl className="sensor-facts">
        <div><dt>Measures</dt><dd>{p.measures.join(' · ')}</dd></div>
        <div><dt>Where</dt><dd>{p.placement}</dd></div>
        <div><dt>Product</dt><dd><Product product={p.product} /></dd></div>
        <div><dt>Connectivity</dt><dd>{p.connectivity.join(' · ')}</dd></div>
        <div><dt>Payload</dt><dd><code>{p.sensorType}</code></dd></div>
      </dl>
      <Feeds feeds={p.feeds} />
      <Source url={p.sourceUrl} />
    </article>
  );
}

function VisionList() {
  return (
    <>
      <p className="vision-intro">
        Cameras with on-site video analysis are an alternative (or addition) to some sensors. The idea: the video is
        analysed in the store and only the results - counts and percentages - are sent to the twin, in the same format as a
        sensor.
      </p>
      <div className="sensor-grid">
        {VISION_OPTIONS.map((v) => <VisionCard key={v.id} v={v} />)}
      </div>
    </>
  );
}

function VisionCard({ v }: { v: VisionOption }) {
  return (
    <article className="sensor-card">
      <header className="sensor-head">
        <h4 className="sensor-title"><Icon name={v.icon} size={18} tone="brand" />{v.title}</h4>
        <span className="status-tag tag-muted">Proposed</span>
      </header>
      <p className="sensor-what">{v.what}</p>
      <dl className="sensor-facts">
        <div><dt>Where</dt><dd>{v.placement}</dd></div>
        <div><dt>Product</dt><dd><Product product={v.product} /></dd></div>
        <div><dt>Instead of</dt><dd>{v.alternativeTo}</dd></div>
        <div><dt>Payload</dt><dd><code>{v.sensorType}</code></dd></div>
      </dl>
      <Feeds feeds={v.feeds} />
      <Source url={v.sourceUrl} />
    </article>
  );
}

function Product({ product }: { product: ProductRef }) {
  return (
    <>
      {product.vendor ? `${product.vendor} ` : ''}{product.name}
      {product.placeholder && <span className="sim-tag">Placeholder</span>}
    </>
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

function Source({ url }: { url: string | null }) {
  return (
    <footer className="sensor-source">
      Source: {url ? <a href={url} target="_blank" rel="noreferrer">{url.replace(/^https?:\/\//, '')}</a> : <span className="muted-inline">to follow with the chosen product</span>}
    </footer>
  );
}
