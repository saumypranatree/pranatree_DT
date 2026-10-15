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
  badges: Partial<Record<Route, NavBadge>>;
}

/** Page menu: left rail on desktop (icons only on narrow screens), bottom bar on phones. Plain hash links. */
export function Sidebar({ route, badges }: Props) {
  return (
    <nav className="sidebar" aria-label="Dashboard pages">
      {ITEMS.map((it) => {
        const b = badges[it.route];
        return (
          <a
            key={it.route}
            href={routeHref(it.route)}
            className={`nav-item ${route === it.route ? 'active' : ''}`}
            aria-current={route === it.route ? 'page' : undefined}
            title={b ? `${it.label} - ${b.title}` : it.label}
          >
            <span className="nav-icon">
              <Icon name={it.icon} size={22} />
              {b && b.count > 0 && <span className={`nav-badge nav-badge-${b.tone}`}>{b.count}</span>}
            </span>
            <span className="nav-label">{it.label}</span>
          </a>
        );
      })}
    </nav>
  );
}
