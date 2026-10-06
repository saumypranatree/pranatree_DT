import type { ReactNode } from 'react';

interface Props {
  title: string;
  subtitle?: ReactNode;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
}

/** Titled card used for every data group. */
export function Panel({ title, subtitle, aside, children, className }: Props) {
  return (
    <section className={`panel ${className ?? ''}`}>
      <header className="panel-head">
        <div>
          <h2 className="panel-title">{title}</h2>
          {subtitle && <div className="panel-sub">{subtitle}</div>}
        </div>
        {aside && <div className="panel-aside">{aside}</div>}
      </header>
      <div className="panel-body">{children}</div>
    </section>
  );
}

/** Small heading inside a panel. */
export function SubHead({ children }: { children: ReactNode }) {
  return <h3 className="subhead">{children}</h3>;
}
