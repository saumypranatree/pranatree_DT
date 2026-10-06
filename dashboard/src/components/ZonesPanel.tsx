import type { TwinState } from '../twin/types';
import { fmt } from '../lib/names';
import { BarRow } from './BarRow';
import { Panel, SubHead } from './Panel';

interface Props { state: TwinState | null; onFocus: (path: string) => void; }

/** (d) Visits per hour per zone and most visited aisles. */
export function ZonesPanel({ state, onFocus }: Props) {
  const zones = state ? [...state.zones].sort((a, b) => b.visits_per_hour - a.visits_per_hour) : [];
  const maxZone = Math.max(1, ...zones.map((z) => z.visits_per_hour));
  const aisles = state?.aisles ?? [];
  const maxAisle = Math.max(1, ...aisles.map((a) => a.visits_per_hour));
  return (
    <Panel title="Zones & aisles" subtitle="Where shoppers go (visits per hour)">
      <SubHead>Zones</SubHead>
      <div className="bars">
        {zones.map((z) => (
          <BarRow key={z.zone} label={z.title} value={z.visits_per_hour} max={maxZone} display={`${fmt.int(z.visits_per_hour)} / h`} />
        ))}
      </div>
      <SubHead>Most visited aisles</SubHead>
      <div className="bars">
        {aisles.map((a, i) => (
          <BarRow
            key={a.name}
            badge={`#${i + 1}`}
            label={a.name}
            value={a.visits_per_hour}
            max={maxAisle}
            display={`${fmt.int(a.visits_per_hour)} / h`}
            note={<>Top item: <b>{a.top_item || '-'}</b></>}
            onClick={a.fixtures[0] ? () => onFocus(a.fixtures[0]) : undefined}
            title={a.fixtures[0] ? `${a.name} - show in twin` : undefined}
          />
        ))}
      </div>
    </Panel>
  );
}
