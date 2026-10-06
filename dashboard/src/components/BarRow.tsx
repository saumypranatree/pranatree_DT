import type { ReactNode } from 'react';

export type Tone = 'accent' | 'good' | 'warn' | 'crit' | 'muted';

interface Props {
  label: ReactNode;
  value: number;
  max: number;
  display: ReactNode;
  tone?: Tone;
  note?: ReactNode;      // second line under the label (muted)
  badge?: ReactNode;     // left of the label, e.g. rank "#1"
  onClick?: () => void;
  title?: string;
}

/** One horizontal bar: label left, value right, thin bar underneath. Clickable rows focus the twin. */
export function BarRow({ label, value, max, display, tone = 'accent', note, badge, onClick, title }: Props) {
  const pct = max > 0 ? Math.max(0, Math.min(100, (value / max) * 100)) : 0;
  const Tag = onClick ? 'button' : 'div';
  return (
    <Tag className={`bar-row ${onClick ? 'clickable' : ''}`} onClick={onClick} title={title} type={onClick ? 'button' : undefined}>
      <div className="bar-line">
        {badge && <span className="bar-badge">{badge}</span>}
        <span className="bar-label">{label}</span>
        <span className={`bar-value tone-text-${tone === 'accent' || tone === 'muted' ? 'plain' : tone}`}>{display}</span>
      </div>
      <div className="bar-track">
        <div className={`bar-fill tone-${tone}`} style={{ width: `${pct}%` }} />
      </div>
      {note && <div className="bar-note">{note}</div>}
    </Tag>
  );
}
