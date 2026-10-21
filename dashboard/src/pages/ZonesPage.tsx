import type { TwinState } from '../twin/types';
import { fmt } from '../lib/names';
import { BarRow } from '../components/BarRow';
import { Stat } from '../components/Stat';

interface Props { state: TwinState | null; onFocus: (path: string) => void; }

/** Where shoppers go: visits per hour per zone and the top aisles - ranked by footfall + sales (score, 50 % each by
 *  default; shown as #1/#2/#3 in the twin). */
export function ZonesPage({ state, onFocus }: Props) {
  const zones = state ? [...state.zones].sort((a, b) => b.visits_per_hour - a.visits_per_hour) : [];
  const maxZone = Math.max(1, ...zones.map((z) => z.visits_per_hour));
  const aisles = state?.aisles ?? [];
  // bar = rank score (0..1); a twin before 1.18.0 sends no score -> bar = visits like before
  const aisleValue = (a: (typeof aisles)[number]) => a.score ?? a.visits_per_hour;
  const maxAisle = aisles.some((a) => a.score != null) ? 1 : Math.max(1, ...aisles.map((a) => a.visits_per_hour));
  const s = state?.store;
  const hours = state ? Math.max(state.sim_time_s / 3600, 1e-6) : 0;

  return (
    <section className="panel page-panel">
      <header className="page-head">
        <div>
          <h2 className="panel-title">Zones & aisles</h2>
          <div className="panel-sub">Where shoppers go (visits per hour) · aisles ranked by footfall + sales; ranks #1 / #2 / #3 are shown in the twin on this page</div>
        </div>
      </header>
      <div className="page-scroll">
        <div className="stat-grid">
          <Stat label="Shoppers" value={fmt.int(s?.customers)} />
          <Stat label="Zone visits / h" value={s ? fmt.int(s.visits_total / hours) : '-'} />
          <Stat label="Avg stop" value={fmt.secs(s?.avg_stop_s)} />
        </div>
        <div className="zones-cols">
          <div>
            <h3 className="subhead">Zones</h3>
            <div className="bars">
              {!state && <div className="muted">Waiting for twin data ...</div>}
              {zones.map((z) => (
                <BarRow key={z.zone} label={z.title} value={z.visits_per_hour} max={maxZone} display={`${fmt.int(z.visits_per_hour)} / h`} />
              ))}
            </div>
          </div>
          <div>
            <h3 className="subhead">Top aisles (footfall + sales) <span className="subhead-note">click to show in twin</span></h3>
            <div className="bars">
              {aisles.map((a, i) => (
                <BarRow
                  key={a.name}
                  badge={`#${i + 1}`}
                  label={a.name}
                  value={aisleValue(a)}
                  max={maxAisle}
                  display={a.sales_units != null
                    ? `${fmt.int(a.visits_per_hour)} / h · ${fmt.int(a.sales_units)} sold`
                    : `${fmt.int(a.visits_per_hour)} / h`}
                  note={<>Top item: <b>{a.top_item || '-'}</b>{a.score != null && <> · score {Math.round(a.score * 100)}</>}</>}
                  onClick={a.fixtures[0] ? () => onFocus(a.fixtures[0]) : undefined}
                  title={a.fixtures[0] ? `${a.name} - show in twin` : undefined}
                />
              ))}
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
