import { Fragment } from 'react';
import { routeHref, type Route } from '../hooks/useHashRoute';
import { Icon, type IconName } from './Icon';

export interface NavBadge { count: number; tone: 'warn' | 'crit'; title: string; }

const ITEMS: { route: Route; label: string; icon: IconName }[] = [
  { route: 'overview', label: 'Overview', icon: 'overview' },
  { route: 'shelves', label: 'Shelves', icon: 'shelves' },
  { route: 'fridges', label: 'Fridges', icon: 'fridges' },
  { route: 'environment', label: 'Environment', icon: 'climate' },
  { route: 'checkouts', label: 'Checkouts', icon: 'checkouts' },
  { route: 'zones', label: 'Zones', icon: 'zones' },
  { route: 'sensors', label: 'IoT Sensors', icon: 'sensor' },
];

interface Props {
  route: Route;
  /** second part of the hash (#/overview/cameras -> 'cameras') */
  sub: string;
  badges: Partial<Record<Route, NavBadge>>;
}

/** Page menu: left rail on desktop (icons only on narrow screens), bottom bar on phones. Plain hash links. */
export function Sidebar({ route, sub, badges }: Props) {
  return (
    <nav className="sidebar" aria-label="Dashboard pages">
      {ITEMS.map((it) => {
        const b = badges[it.route];
        const onCameras = route === 'overview' && sub === 'cameras';
        const active = route === it.route && !(it.route === 'overview' && onCameras);
        return (
          <Fragment key={it.route}>
          <a
            href={routeHref(it.route)}
            className={`nav-item ${active ? 'active' : ''}`}
            aria-current={active ? 'page' : undefined}
            title={b ? `${it.label} - ${b.title}` : it.label}
          >
            <span className="nav-icon">
              <Icon name={it.icon} size={22} />
              {b && b.count > 0 && <span className={`nav-badge nav-badge-${b.tone}`}>{b.count}</span>}
            </span>
            <span className="nav-label">{it.label}</span>
          </a>
          {it.route === 'overview' && (
            <a href={routeHref('overview', 'cameras')} className={`nav-item nav-sub ${onCameras ? 'active' : ''}`}
              aria-current={onCameras ? 'page' : undefined} title="Cameras - the virtual CCTV cameras, switch the stream to one">
              <span className="nav-icon"><Icon name="camera" size={18} /></span>
              <span className="nav-label">Cameras</span>
            </a>
          )}
          </Fragment>
        );
      })}
    </nav>
  );
}
