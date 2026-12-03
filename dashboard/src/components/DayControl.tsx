import { useEffect, useRef, useState } from 'react';
import type { TwinCommand, TwinDay } from '../twin/types';

interface Props {
  day: TwinDay | undefined;
  send: (cmd: TwinCommand) => void;
  disabled: boolean;
}

function formatHour(h: number): string {
  const minutes = Math.round(h * 60) % (24 * 60);
  const h24 = Math.floor(minutes / 60);
  return `${h24 % 12 || 12}:${String(minutes % 60).padStart(2, '0')} ${h24 < 12 ? 'AM' : 'PM'}`;
}

/** Time of the simulated store day: clock, play / pause and a slider to jump to an hour. The hour drives the number of
 * shoppers and the static heat (SIMULATED, see store_day.py). Hidden when the twin has no store day. */
export function DayControl({ day, send, disabled }: Props) {
  const [drag, setDrag] = useState<number | null>(null);
  const timer = useRef<number | null>(null);
  useEffect(() => () => { if (timer.current != null) window.clearTimeout(timer.current); }, []);
  if (!day) return null;

  const shown = drag ?? day.hour;
  const onSlide = (h: number) => {
    setDrag(h);
    if (timer.current != null) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => {      // one jump per pause, not one per pixel (each jump re-fills the heat)
      timer.current = null;
      send({ cmd: 'day_time', hour: h });
      window.setTimeout(() => setDrag(null), 600);
    }, 200);
  };

  return (
    <div className="tb-group tb-day" role="group" aria-label="Store day">
      <button
        type="button"
        className="tb-btn tb-icon-btn"
        onClick={() => send({ cmd: 'day_play', on: !day.playing })}
        disabled={disabled}
        title={day.playing ? 'Pause the store day' : 'Play the store day'}
        aria-label={day.playing ? 'Pause the store day' : 'Play the store day'}
      >
        {day.playing ? '❚❚' : '▶'}
      </button>
      <span className="tb-day-time" title="Simulated time of day">{drag != null ? formatHour(shown) : day.label}</span>
      <input
        type="range"
        className="tb-day-slider"
        min={day.start_h}
        max={day.end_h}
        step={0.25}
        value={shown}
        onChange={(e) => onSlide(Number(e.target.value))}
        disabled={disabled}
        aria-label="Time of day"
        title="Drag to jump to a time of the simulated store day"
      />
      <span className="tb-note" title={day.figures != null ? `${day.people} shoppers: ${day.figures} animated people drawn, ${day.discs ?? day.people - day.figures} discs drawn${day.discs === 0 && day.people > day.figures ? ` (${day.people - day.figures} more shoppers are counted but not drawn)` : ''}` : 'Shoppers in the store now'}>
        {day.people} in store{day.figures ? ` · ${day.figures} animated` : ''}
      </span>
    </div>
  );
}
