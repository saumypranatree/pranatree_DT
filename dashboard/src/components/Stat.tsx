/** Small number tile (label above, big value). */
export function Stat({ label, value, tone }: { label: string; value: string; tone?: 'warn' | 'crit' | 'good' }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className={`stat-value ${tone ? `tone-text-${tone}` : ''}`}>{value}</div>
    </div>
  );
}
