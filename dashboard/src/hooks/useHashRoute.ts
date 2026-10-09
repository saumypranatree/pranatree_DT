import { useCallback, useEffect, useState } from 'react';

/** Dashboard pages; the URL hash (#/shelves ...) selects one so pages can be linked and Back works. */
export const ROUTES = ['overview', 'shelves', 'fridges', 'environment', 'checkouts', 'zones', 'icons'] as const;   // icons = catalog, not in the menu
export type Route = (typeof ROUTES)[number];

function parse(): Route {
  const h = window.location.hash.replace(/^#\/?/, '').split(/[/?]/)[0];
  return (ROUTES as readonly string[]).includes(h) ? (h as Route) : 'overview';
}

export function routeHref(r: Route): string {
  return `#/${r}`;
}

/** Current page from the URL hash; navigate() pushes a history entry (browser Back returns to the last page). */
export function useHashRoute(): [Route, (r: Route) => void] {
  const [route, setRoute] = useState<Route>(parse);
  useEffect(() => {
    const on = () => setRoute(parse());
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  const navigate = useCallback((r: Route) => {
    window.location.hash = routeHref(r);
  }, []);
  return [route, navigate];
}
