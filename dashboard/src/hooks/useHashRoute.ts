import { useCallback, useEffect, useState } from 'react';

/** Dashboard pages; the URL hash (#/shelves ...) selects one so pages can be linked and Back works. */
// icons = catalog, not in the menu; how = "How it works" (header button). Sub-pages: #/sensors/vision
export const ROUTES = ['overview', 'shelves', 'fridges', 'environment', 'checkouts', 'zones', 'sensors', 'how', 'icons'] as const;
export type Route = (typeof ROUTES)[number];

function parse(): Route {
  const h = window.location.hash.replace(/^#\/?/, '').split(/[/?]/)[0];
  return (ROUTES as readonly string[]).includes(h) ? (h as Route) : 'overview';
}

export function routeHref(r: Route, sub?: string): string {
  return sub ? `#/${r}/${sub}` : `#/${r}`;
}

/** Second part of the hash (#/sensors/vision -> 'vision'), '' if none. */
function parseSub(): string {
  return window.location.hash.replace(/^#\/?/, '').split(/[?]/)[0].split('/')[1] ?? '';
}

/** Sub-page of the current page from the URL hash (tabs inside a page). */
export function useHashSub(): string {
  const [sub, setSub] = useState<string>(parseSub);
  useEffect(() => {
    const on = () => setSub(parseSub());
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return sub;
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
