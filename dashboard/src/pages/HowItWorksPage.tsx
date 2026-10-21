import { FlowDiagram } from '../components/FlowDiagram';
import { Icon, type IconName } from '../components/Icon';
import { routeHref } from '../hooks/useHashRoute';

interface Feature { icon: IconName; title: string; text: string; simulated?: boolean; planned?: boolean }

/** Plain-language feature list for visitors (non-technical). Keep every sentence true for the current build. */
const FEATURES: Feature[] = [
  {
    icon: 'overview',
    title: 'A live 3D copy of the store',
    text: 'A detailed 3D model of the supermarket runs in NVIDIA Isaac Sim on a computer with an NVIDIA graphics card. '
      + 'The picture is streamed live into this page, much like a video call: you can switch cameras, click objects and '
      + 'see their information right in the 3D view.',
  },
  {
    icon: 'people',
    title: 'Shoppers and a heatmap',
    text: 'Virtual shoppers walk in, visit shelves, fridges, produce and the bakery, queue at the checkouts and leave. '
      + 'A heatmap on the floor shows where they walk and stand most; the Zones page ranks the top aisles by footfall and sales.',
    simulated: true,
  },
  {
    icon: 'fridges',
    title: 'Fridges, shelves and store air',
    text: 'Every fridge door, shelf, produce stand and the store air has live values: temperature, door open or closed, '
      + 'stock level, CO₂ and humidity. Click a shelf or a fridge on its page and the 3D camera flies there and pins its '
      + 'information panel.',
    simulated: true,
  },
  {
    icon: 'bell',
    title: 'Alerts',
    text: 'When a value leaves its safe range - a fridge getting warm, a door left open, low stock, a long queue or '
      + 'stale air - the dashboard raises an alert. Temperature, door and air alerts pop up with a sound, and one click '
      + 'shows the problem in the 3D store.',
  },
  {
    icon: 'incident',
    title: 'Try an incident',
    text: 'The "Incident" button starts a demo problem - a fridge failure, an open door, a ventilation or AC failure - so '
      + 'you can watch the values drift, the alerts appear and everything return to normal after a reset.',
    simulated: true,
  },
  {
    icon: 'lamp',
    title: 'Lighting and energy',
    text: 'Dim the store lights and switch the outdoor lights from the dashboard and see the change in 3D. Power use is '
      + 'estimated from placeholder lamp and fridge ratings and shown over the last 30 minutes.',
    simulated: true,
  },
  {
    icon: 'camera',
    title: 'Camera views',
    text: 'Saved views of the store - including a view from above and one over the parking lot - and a free camera. '
      + 'The camera glides smoothly from one view to the next.',
  },
  {
    icon: 'sensor',
    title: 'Real sensors and cameras (next step)',
    text: 'Temperature probes, door contacts, shelf sensors, air-quality sensors, power meters, people counters and '
      + 'camera analytics can send their readings over MQTT or AWS IoT. Each one replaces a simulated value; the dashboard '
      + 'stays the same.',
    planned: true,
  },
  {
    icon: 'cloud',
    title: 'Running in the cloud',
    text: 'The twin needs a computer with an NVIDIA RTX graphics card. That can be a server in the cloud or on site; '
      + 'the dashboard then opens in any web browser. This demo runs on a single GPU computer, and one browser at a time '
      + 'can watch the live 3D stream.',
    planned: true,
  },
];

const REAL_TODAY = [
  'The 3D model of the store and the live 3D stream',
  'Cameras, click-to-fly and the information panels in 3D',
  'Lights in the 3D scene (dimmer, outdoor lights, sun and shadows)',
  'Alert rules and safe ranges',
];
const SIMULATED_TODAY = [
  'Shoppers, checkout queues and the heatmap',
  'Stock levels, fridge temperatures and door states',
  'Store air: temperature, humidity and CO₂',
  'Power use (placeholder ratings) and demo incidents',
];

/** "How it works" for website visitors: what the digital twin does, in plain language, and what is simulated. */
export function HowItWorksPage() {
  return (
    <section className="panel page-panel how-page">
      <div className="page-scroll">
        <div className="how-wrap">
          <header className="how-hero">
            <span className="how-kicker"><Icon name="info" size={16} />How it works</span>
            <h2 className="how-title">A digital twin of a supermarket</h2>
            <p className="how-lead">
              A digital twin is a live, virtual copy of a real place. This one shows a supermarket in 3D together with
              what is happening inside it - shoppers, fridges, shelves, store air and energy - so problems can be seen
              at a glance and found in the store with one click.
            </p>
            <p className="how-note">
              <span className="sim-tag">Demo</span> No real sensors are connected yet: the numbers you see are produced by
              the twin's own simulation. Real sensors and cameras plug into the same place later.
            </p>
          </header>

          <h3 className="subhead">The flow</h3>
          <FlowDiagram />

          <h3 className="subhead">What it does</h3>
          <div className="how-grid">
            {FEATURES.map((f) => (
              <article key={f.title} className={`how-card ${f.planned ? 'how-card-planned' : ''}`}>
                <h4 className="how-card-title">
                  <Icon name={f.icon} size={20} tone={f.planned ? 'neutral' : 'brand'} />
                  {f.title}
                </h4>
                <p>{f.text}</p>
                {(f.simulated || f.planned) && (
                  <span className={`status-tag ${f.planned ? 'tag-muted' : 'tag-warn'}`}>{f.planned ? 'Planned' : 'Simulated data'}</span>
                )}
              </article>
            ))}
          </div>

          <h3 className="subhead">Real today, simulated today</h3>
          <div className="how-split">
            <div className="how-list how-list-real">
              <div className="how-list-head"><span className="status-tag tag-ok">Working today</span></div>
              <ul>{REAL_TODAY.map((t) => <li key={t}>{t}</li>)}</ul>
            </div>
            <div className="how-list how-list-sim">
              <div className="how-list-head"><span className="status-tag tag-warn">Simulated until sensors are installed</span></div>
              <ul>{SIMULATED_TODAY.map((t) => <li key={t}>{t}</li>)}</ul>
            </div>
          </div>

          <div className="how-cta">
            <a className="cta-btn cta-primary" href={routeHref('overview')}><Icon name="overview" size={18} />Open the live twin</a>
            <a className="cta-btn" href={routeHref('sensors')}><Icon name="sensor" size={18} />Proposed sensors</a>
            <a className="cta-btn" href={routeHref('sensors', 'vision')}><Icon name="vision" size={18} />Computer vision options</a>
          </div>
        </div>
      </div>
    </section>
  );
}
