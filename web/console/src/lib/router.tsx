/* A ~40-line router.
 *
 * The console has six routes and no nested layouts. react-router would be a
 * dependency, a bundle and an upgrade treadmill to express `switch (path)`. If
 * this grows loaders, nested layouts or data revalidation, swap it out — that is
 * the point at which a real router starts paying for itself. */

import { useCallback, useEffect, useState } from "react";

export function useRoute(): readonly [string, (to: string) => void] {
  const [path, setPath] = useState(() => window.location.pathname);

  useEffect(() => {
    const onPop = () => setPath(window.location.pathname);
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  const navigate = useCallback((to: string) => {
    if (to === window.location.pathname) return;
    window.history.pushState({}, "", to);
    setPath(to);
  }, []);

  return [path, navigate] as const;
}

export function Link(
  props: React.AnchorHTMLAttributes<HTMLAnchorElement> & {
    to: string;
    navigate: (to: string) => void;
  },
): React.ReactElement {
  const { to, navigate, onClick, ...rest } = props;
  return (
    <a
      href={to}
      onClick={(event) => {
        // Let the browser handle modified clicks — open-in-new-tab must keep working.
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
        event.preventDefault();
        navigate(to);
        onClick?.(event);
      }}
      {...rest}
    />
  );
}
