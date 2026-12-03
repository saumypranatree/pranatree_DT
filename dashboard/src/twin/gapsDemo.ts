/** ?demo gap detection: the scan of the real stage (data/shelfGaps.ts, written by scripts/gen_shelf_gaps_demo.py)
 *  in the shape of TwinState.gaps. No 3D boxes in ?demo - only the numbers and the list. */
import { SHELF_GAPS_DEMO, SHELF_GAPS_SKIPPED } from '../data/shelfGaps';
import type { TwinGaps, TwinGapShelf } from './types';

export function demoGaps(on: boolean, selected: string | null): TwinGaps {
  if (!on) return { on: false };
  const shelves: Record<string, TwinGapShelf> = {};
  let gaps = 0, missing = 0, withGaps = 0;
  for (const [path, s] of Object.entries(SHELF_GAPS_DEMO)) {
    shelves[path] = { count: s.count, missing: s.missing, row_empty: s.row_empty };
    gaps += s.count; missing += s.missing; if (s.count) withGaps += 1;
  }
  const out: TwinGaps = { on, shelves, total: { gaps, missing, shelves: withGaps }, skipped: [...SHELF_GAPS_SKIPPED] };
  const sel = selected ? SHELF_GAPS_DEMO[selected] : undefined;
  if (selected && sel) out.selected = { path: selected, ...sel };
  return out;
}
