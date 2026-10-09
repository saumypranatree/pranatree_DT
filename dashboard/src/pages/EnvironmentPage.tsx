import { useMemo } from 'react';
import { ALERTS, type DtData, type EnvKey, type TwinState } from '../twin/types';
import { ENV_KEYS, ENV_META, envLevel, fmtEnv, INCIDENT_ICON, rangeText, toneOf } from '../lib/environment';
import { ENV_ICON } from '../lib/alerts';
import { Icon } from '../components/Icon';
import { tempInRange } from '../lib/fixtures';
import { fmt, prettyName, TYPE_LABEL } from '../lib/names';
import { HISTORY_WINDOW_MS, type EnvSample } from '../hooks/useEnvHistory';
import { LineChart, type ChartLine } from '../components/LineChart';

interface Props {
  state: TwinState | null;
  data: DtData | null;
  history: EnvSample[];
  selectedPath: string | null;
  onFocus: (path: string) => void;
}

const LEVEL_TEXT = { ok: 'Normal', warning: 'Warning', critical: 'Critical' };
const ICON_TONE = { ok: 'ok', warning: 'warn', critical: 'crit' } as const;
const TEMP_TYPES = ['wall_fridge', 'fridge', 'meat_fridge', 'vending', 'bakery'];

/** Threshold lines of a reading for the chart (warning + critical, where a limit exists). */
function limitLines(key: EnvKey): ChartLine[] {
  const out: ChartLine[] = [];
  for (const sev of ['warning', 'critical'] as const) {
    const [lo, hi] = ALERTS.env[key][sev];
    const tone = sev === 'critical' ? 'crit' : 'warn';
    if (lo != null) out.push({ value: lo, tone, label: `${sev} < ${lo}` });
    if (hi != null) out.push({ value: hi, tone, label: `${sev} > ${hi}` });
  }
  return out;
}

/** Store air (one sensor for the sales floor: temperature, humidity, CO2), 30-minute chart, fixture temperatures. */
export function EnvironmentPage({ state, data, history, selectedPath, onFocus }: Props) {
  const env = state?.environment;

  // temperature points: wall-fridge cabinets, fridges, meat fridges, vending, bakery (+ any door out of range)
  const points = useMemo(() => {
    if (!state) return [];
    return Object.entries(state.fixtures)
      .filter(([path, f]) => TEMP_TYPES.includes(f.type) && f.temperature_c != null
        && (!(data?.objects[path] as { cabinet?: string } | undefined)?.cabinet || tempInRange(f) === false))
      .sort((a, b) => Number(tempInRange(a[1]) !== false) - Number(tempInRange(b[1]) !== false)
        || a[0].localeCompare(b[0], undefined, { numeric: true }));
  }, [state, data]);
  const outOfRange = points.filter(([, f]) => tempInRange(f) === false).length;

  return (
    <section className="panel page-panel">
      <header className="page-head">
        <div>
          <h2 className="panel-title">Store environment</h2>
          <div className="panel-sub">
            Store sensor on the sales floor
            {env ? (
              <>
                {' · '}CO₂ follows the
                <span className="env-people" title="People in the store (customers + staff)">
                  <Icon name="people" size={16} tone="neutral" /><b>{env.people}</b>
                </span>
                people in the store
              </>
            ) : null}
            {env?.simulated && <span className="sim-tag" title="Placeholder values until real sensors are connected">simulated</span>}
          </div>
        </div>
      </header>

      <div className="page-scroll">
        {!state && <div className="muted">Waiting for twin data ...</div>}
        {state && !env && <div className="muted">This twin version sends no environment data - update and restart the extension.</div>}

        {env && (
          <>
            <div className="env-cards">
              {ENV_KEYS.map((key) => {
                const lvl = envLevel(key, env[key]);
                const m = ENV_META[key];
                return (
                  <div key={key} className={`env-card env-${toneOf(lvl)}`}>
                    <div className="env-card-label"><Icon name={ENV_ICON[key]} size={20} tone={ICON_TONE[lvl]} />{m.label}</div>
                    <div className="env-card-value">{fmtEnv(key, env[key])}<span className="kpi-unit">{m.unit}</span></div>
                    <div className="env-card-foot">
                      <span className={`env-level tone-text-${toneOf(lvl)}`}>{LEVEL_TEXT[lvl]}</span>
                      <span className="muted-inline">normal {rangeText(key)}</span>
                    </div>
                  </div>
                );
              })}
            </div>

            {env.incidents.length > 0 && (
              <div className="env-incidents">
                <Icon name="incident" size={20} tone="crit" className="env-incidents-icon" />
                <b>Simulated incident running:</b>
                {env.incidents.map((i) => (
                  <span key={`${i.kind}:${i.target ?? ''}`} className="env-incident">
                    <Icon name={INCIDENT_ICON[i.kind]} size={16} tone="crit" />
                    {i.label}{i.target ? ` (${prettyName(i.target)})` : ''} · {Math.round(i.since_s)} s
                  </span>
                ))}
                <span className="muted-inline">Reset from the twin toolbar (Incident)</span>
              </div>
            )}

            <h3 className="subhead">Last 30 minutes <span className="subhead-note">dashed lines = alert limits</span></h3>
            <div className="env-charts">
              {ENV_KEYS.map((key) => {
                const m = ENV_META[key];
                const pts = history.map((s) => ({ ts: s.ts, v: s[key] }));
                // critical lines only once the warning line is crossed (keeps the normal-day chart readable)
                const crossed = envLevel(key, env[key]) !== 'ok' || pts.some((p) => envLevel(key, p.v) !== 'ok');
                const lines = limitLines(key).filter((l) => l.tone === 'warn' || crossed);
                return (
                  <div key={key} className="env-chart">
                    <div className="env-chart-head">
                      <span className="env-chart-label"><Icon name={ENV_ICON[key]} size={16} tone="neutral" />{m.label}</span>
                      <b style={{ color: m.color }}>{fmtEnv(key, env[key])} {m.unit}</b>
                    </div>
                    <LineChart points={pts} windowMs={HISTORY_WINDOW_MS} color={m.color} unit={m.unit} decimals={m.decimals}
                      lines={lines} label={`${m.label}, last 30 minutes`} />
                  </div>
                );
              })}
            </div>
          </>
        )}

        {state && (
          <>
            <h3 className="subhead">
              Temperature points{' '}
              <span className="subhead-note">
                {outOfRange ? <span className="tone-text-crit">{outOfRange} out of range</span> : 'all in range'} · click to show in the twin
              </span>
            </h3>
            <div className="unit-grid">
              {points.map(([path, f]) => {
                const r = ALERTS.tempRangeC[f.type];
                const ok = tempInRange(f) !== false;
                return (
                  <button key={path} type="button"
                    className={`unit-card ${ok ? '' : 'cab-crit'} ${selectedPath === path ? 'is-active' : ''}`}
                    onClick={() => onFocus(path)} title={`${prettyName(path)} - show in twin`}>
                    <span className="unit-top">
                      <span className="unit-name">{prettyName(path)}</span>
                      <span className={`unit-temp ${ok ? '' : 'tone-text-crit'}`}>{fmt.temp(f.temperature_c)}</span>
                    </span>
                    <span className="unit-meta">
                      <span>{TYPE_LABEL[f.type]}</span>
                      <span>safe {r[0]}..{r[1]} °C</span>
                    </span>
                  </button>
                );
              })}
            </div>
          </>
        )}
      </div>
    </section>
  );
}
