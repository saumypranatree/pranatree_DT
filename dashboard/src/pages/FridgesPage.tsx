import { useMemo, useState } from 'react';
import { ALERTS, type DtData, type FixtureLive, type TwinState } from '../twin/types';
import { fmt, prettyName, TYPE_LABEL } from '../lib/names';
import { fixturesOf, POWER_GROUPS } from '../lib/derived';
import { tempInRange, wallCabinets, type Cabinet, type DoorInfo, type Health } from '../lib/fixtures';

interface Props {
  state: TwinState | null;
  data: DtData | null;
  selectedPath: string | null;
  onFocus: (path: string) => void;
}

const naturalSort = (a: [string, FixtureLive], b: [string, FixtureLive]) =>
  a[0].localeCompare(b[0], undefined, { numeric: true });

const HEALTH_TEXT: Record<Health, string> = { ok: 'OK', warn: 'Warning', crit: 'Warning' };

/** Wall-fridge cabinets (5 doors each), the other fridges / vending and power per group. */
export function FridgesPage({ state, data, selectedPath, onFocus }: Props) {
  const cabinets = useMemo(() => wallCabinets(state, data), [state, data]);
  const units = useMemo(() => (state ? fixturesOf(state, ['meat_fridge', 'fridge', 'vending']).sort(naturalSort) : []), [state]);
  const groups = useMemo(() => {
    if (!state) return [];
    return POWER_GROUPS.map((g) => {
      const fx = fixturesOf(state, g.types).filter(([, f]) => f.power_w != null);
      return { ...g, count: fx.length, watts: fx.reduce((s, [, f]) => s + f.power_w!, 0) };
    }).filter((g) => g.count > 0);
  }, [state]);
  const range = ALERTS.tempRangeC.wall_fridge;
  const attention = cabinets.filter((c) => c.health !== 'ok').length
    + units.filter(([, f]) => tempInRange(f) === false || f.door_status === ALERTS.doorOpen).length;
  const fridgePower = groups.filter((g) => !g.types.includes('light') && !g.types.includes('bakery')).reduce((s, g) => s + g.watts, 0);
  const maxGroup = Math.max(1, ...groups.map((g) => g.watts));

  return (
    <section className="panel page-panel">
      <header className="page-head">
        <div>
          <h2 className="panel-title">Fridges & cold chain</h2>
          <div className="panel-sub">
            {cabinets.length} wall-fridge cabinets · {units.length} other units · refrigeration {fmt.watts(fridgePower)} ·{' '}
            <span className={attention ? 'tone-text-warn' : 'tone-text-good'}>{attention ? `${attention} need attention` : 'all OK'}</span>
          </div>
        </div>
      </header>

      <div className="page-scroll">
        {!state && <div className="muted">Waiting for twin data ...</div>}
        <h3 className="subhead">Wall fridges <span className="subhead-note">safe {range[0]}..{range[1]} °C · click a door or the title to show it in the twin</span></h3>
        <div className="cabinet-grid">
          {cabinets.map((c) => <CabinetCard key={c.path} c={c} range={range} selectedPath={selectedPath} onFocus={onFocus} />)}
        </div>

        <h3 className="subhead">Meat fridges, fridges & vending</h3>
        <div className="unit-grid">
          {units.map(([path, f]) => <UnitCard key={path} path={path} f={f} active={selectedPath === path} onFocus={onFocus} />)}
        </div>

        <h3 className="subhead">Power by group</h3>
        <div className="power-grid">
          {groups.map((g) => (
            <div key={g.title} className="power-item">
              <div className="power-line"><span>{g.title} <span className="muted-inline">({g.count})</span></span><b>{fmt.watts(g.watts)}</b></div>
              <div className="bar-track"><div className="bar-fill tone-accent" style={{ width: `${(g.watts / maxGroup) * 100}%` }} /></div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function CabinetCard({ c, range, selectedPath, onFocus }: { c: Cabinet; range: [number, number]; selectedPath: string | null; onFocus: (p: string) => void }) {
  const [hover, setHover] = useState<DoorInfo | null>(null);
  const active = selectedPath === c.path || c.doors.some((d) => d.path === selectedPath);
  const avgBad = c.avg != null && (c.avg < range[0] || c.avg > range[1]);
  return (
    <article className={`cab-card cab-${c.health} ${active ? 'is-active' : ''}`}>
      <header className="cab-head">
        <button type="button" className="cab-title" onClick={() => onFocus(c.path)} title={`${c.name} - show in twin`}>
          {c.name}
        </button>
        <span className={`status-tag tag-${c.health}`}>{HEALTH_TEXT[c.health]}</span>
      </header>
      <div className="cab-stats">
        <div className="cab-stat">
          <span className="cab-k">Avg</span>
          <span className={`cab-v ${avgBad ? 'tone-text-crit' : ''}`}>{fmt.temp(c.avg)}</span>
        </div>
        <div className="cab-stat">
          <span className="cab-k">Min / max</span>
          <span className="cab-v">{fmt.dec(c.min)}..{fmt.dec(c.max)}°</span>
        </div>
        <div className="cab-stat">
          <span className="cab-k">Doors open</span>
          <span className={`cab-v ${c.open ? 'tone-text-warn' : ''}`}>{c.open}/{c.doors.length}</span>
        </div>
        <div className="cab-stat">
          <span className="cab-k">Power</span>
          <span className="cab-v">{fmt.watts(c.power)}</span>
        </div>
      </div>
      <div className="door-strip" onMouseLeave={() => setHover(null)}>
        {c.doors.map((d) => {
          const cls = d.inRange === false ? 'door-crit' : d.open ? 'door-open' : 'door-ok';
          return (
            <button
              key={d.path}
              type="button"
              className={`door ${cls} ${selectedPath === d.path ? 'is-active' : ''}`}
              onClick={() => onFocus(d.path)}
              onMouseEnter={() => setHover(d)}
              onFocus={() => setHover(d)}
              onBlur={() => setHover(null)}
              title={`Door ${d.n}: ${fmt.temp(d.f.temperature_c)}, ${d.open ? 'OPEN' : 'closed'}, ${fmt.watts(d.f.power_w)} - show in twin`}
              aria-label={`Door ${d.n}`}
            >
              <span className="door-n">D{d.n}</span>
              <span className="door-t">{fmt.dec(d.f.temperature_c)}°</span>
              <span className="door-s">{d.open ? 'OPEN' : '·'}</span>
            </button>
          );
        })}
      </div>
      <footer className={`cab-foot ${hover ? '' : c.issues.length ? `tone-text-${c.health}` : ''}`}>
        {hover
          ? `Door ${hover.n} · ${fmt.temp(hover.f.temperature_c)} · ${hover.open ? 'open' : 'closed'} · ${fmt.watts(hover.f.power_w)}`
          : c.issues.length ? c.issues.join(' · ') : 'All doors closed and in range'}
      </footer>
    </article>
  );
}

function UnitCard({ path, f, active, onFocus }: { path: string; f: FixtureLive; active: boolean; onFocus: (p: string) => void }) {
  const r = ALERTS.tempRangeC[f.type];
  const ok = tempInRange(f);
  const open = f.door_status === ALERTS.doorOpen;
  const health: Health = ok === false ? 'crit' : open ? 'warn' : 'ok';
  const lo = r ? r[0] - 3 : -5;
  const hi = r ? r[1] + 3 : 10;
  const pos = (v: number) => `${Math.max(0, Math.min(100, ((v - lo) / (hi - lo)) * 100))}%`;
  return (
    <button type="button" className={`unit-card cab-${health} ${active ? 'is-active' : ''}`} onClick={() => onFocus(path)} title={`${prettyName(path)} - show in twin`}>
      <span className="unit-top">
        <span className="unit-name">{prettyName(path)}</span>
        <span className={`unit-temp ${ok === false ? 'tone-text-crit' : ''}`}>{fmt.temp(f.temperature_c)}</span>
      </span>
      {r && f.temperature_c != null && (
        <span className="gauge" aria-label={`safe range ${r[0]} to ${r[1]} °C`}>
          <span className="gauge-band" style={{ left: pos(r[0]), width: `calc(${pos(r[1])} - ${pos(r[0])})` }} />
          <span className={`gauge-mark ${ok === false ? 'bad' : ''}`} style={{ left: pos(f.temperature_c) }} />
        </span>
      )}
      <span className="unit-meta">
        <span>{TYPE_LABEL[f.type]} · {r ? `${r[0]}..${r[1]} °C` : '-'}</span>
        {f.door_status != null && <span className={open ? 'tone-text-warn' : 'tone-text-good'}>{open ? 'Door OPEN' : 'Closed'}</span>}
        <span>{fmt.watts(f.power_w)}</span>
      </span>
    </button>
  );
}
