import { useMemo } from 'react';
import { ALERTS, type FixtureLive, type TwinState } from '../twin/types';
import { fmt, prettyName, TYPE_LABEL } from '../lib/names';
import { fixturesOf, POWER_GROUPS, totalPower } from '../lib/derived';
import { BarRow } from './BarRow';
import { Panel, SubHead } from './Panel';

interface Props { state: TwinState | null; onFocus: (path: string) => void; }

function inRange(f: FixtureLive): boolean | null {
  const r = ALERTS.tempRangeC[f.type];
  if (!r || f.temperature_c == null) return null;
  return f.temperature_c >= r[0] && f.temperature_c <= r[1];
}

const naturalSort = (a: [string, FixtureLive], b: [string, FixtureLive]) =>
  a[0].localeCompare(b[0], undefined, { numeric: true });

/** (c) Fridge temperatures vs safe range, doors, power per fixture and total. */
export function FridgePanel({ state, onFocus }: Props) {
  const units = useMemo(() => (state ? fixturesOf(state, ['meat_fridge', 'fridge', 'vending']).sort(naturalSort) : []), [state]);
  const walls = useMemo(() => (state ? fixturesOf(state, ['wall_fridge']).sort(naturalSort) : []), [state]);
  const groups = useMemo(() => {
    if (!state) return [];
    return POWER_GROUPS.map((g) => {
      const fx = fixturesOf(state, g.types).filter(([, f]) => f.power_w != null);
      return { ...g, count: fx.length, watts: fx.reduce((s, [, f]) => s + f.power_w!, 0) };
    }).filter((g) => g.count > 0);
  }, [state]);
  const lights = useMemo(() => (state ? fixturesOf(state, ['light']).sort(naturalSort) : []), [state]);
  const total = state ? totalPower(state) : 0;
  const maxGroup = Math.max(1, ...groups.map((g) => g.watts));
  const wallBad = walls.filter(([, f]) => inRange(f) === false || f.door_status === 'OPEN').length;

  return (
    <Panel
      title="Fridges & energy"
      subtitle="Temperature vs safe range, doors and power"
      aside={state ? <span className="count-badge accent">{fmt.watts(total)}</span> : undefined}
    >
      {!state && <div className="muted">Waiting for twin data ...</div>}
      <SubHead>Fridges & vending</SubHead>
      <div className="fridge-list">
        {units.map(([path, f]) => <FridgeRow key={path} path={path} f={f} onFocus={onFocus} />)}
      </div>

      <SubHead>
        Wall fridges <span className="subhead-note">safe {ALERTS.tempRangeC.wall_fridge.join('..')} °C{walls.length > 0 && ` · ${walls.length} doors · ${wallBad ? `${wallBad} need attention` : 'all OK'}`}</span>
      </SubHead>
      <div className="tile-grid">
        {walls.map(([path, f]) => {
          const ok = inRange(f);
          const open = f.door_status === 'OPEN';
          const cls = ok === false ? 'tile-crit' : open ? 'tile-warn' : 'tile-ok';
          return (
            <button
              key={path}
              type="button"
              className={`tile ${cls}`}
              onClick={() => onFocus(path)}
              title={`${prettyName(path)} - ${fmt.temp(f.temperature_c)}, door ${f.door_status ?? '-'}, ${fmt.watts(f.power_w)}`}
            >
              <span className="tile-name">{tileName(path)}</span>
              <span className="tile-temp">{fmt.dec(f.temperature_c)}°</span>
              <span className="tile-sub">{open ? 'OPEN' : fmt.watts(f.power_w)}</span>
            </button>
          );
        })}
      </div>

      <SubHead>Power by group {state && <span className="subhead-note">total {fmt.watts(total)}</span>}</SubHead>
      <div className="bars">
        {groups.map((g) => (
          <BarRow key={g.title} label={`${g.title} (${g.count})`} value={g.watts} max={maxGroup} display={fmt.watts(g.watts)} />
        ))}
        {lights.map(([path, f]) => (
          <BarRow key={path} label={`${prettyName(path)} (light)`} value={f.power_w ?? 0} max={maxGroup} display={fmt.watts(f.power_w)} onClick={() => onFocus(path)} />
        ))}
      </div>
    </Panel>
  );
}

/** "SM_WallRefrigerator_Door15" -> "D15", "SM_WallRefrigerator3" -> "W3", "SM_WallRefrigerator" -> "W1". */
function tileName(path: string): string {
  const m = /WallRefrigerator(_Door)?(\d*)$/.exec(path);
  if (!m) return prettyName(path);
  return m[1] ? `D${m[2] || '1'}` : `W${m[2] || '1'}`;
}

function FridgeRow({ path, f, onFocus }: { path: string; f: FixtureLive; onFocus: (p: string) => void }) {
  const r = ALERTS.tempRangeC[f.type];
  const ok = inRange(f);
  const open = f.door_status === 'OPEN';
  const lo = r ? r[0] - 3 : -5;
  const hi = r ? r[1] + 3 : 10;
  const pos = (v: number) => `${Math.max(0, Math.min(100, ((v - lo) / (hi - lo)) * 100))}%`;
  return (
    <button type="button" className="fridge-row" onClick={() => onFocus(path)} title="Show in twin">
      <div className="fridge-top">
        <span className="fridge-name">{prettyName(path)}<span className="fridge-type">{TYPE_LABEL[f.type]}</span></span>
        <span className={`fridge-temp ${ok === false ? 'tone-text-crit' : ''}`}>{fmt.temp(f.temperature_c)}</span>
      </div>
      {r && f.temperature_c != null && (
        <div className="gauge" aria-label={`safe range ${r[0]} to ${r[1]} °C`}>
          <div className="gauge-band" style={{ left: pos(r[0]), width: `calc(${pos(r[1])} - ${pos(r[0])})` }} />
          <div className={`gauge-mark ${ok === false ? 'bad' : ''}`} style={{ left: pos(f.temperature_c) }} />
        </div>
      )}
      <div className="fridge-meta">
        <span>safe {r ? `${r[0]}..${r[1]} °C` : '-'}</span>
        {f.door_status != null && (
          <span className={open ? 'tone-text-warn' : 'tone-text-good'}>door {open ? 'OPEN' : 'closed'}</span>
        )}
        <span>{fmt.watts(f.power_w)}</span>
      </div>
    </button>
  );
}
