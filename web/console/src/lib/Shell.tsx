/* The console frame: sidebar, nav, topbar.
 *
 * Extracted rather than copied into each screen. Two copies of a nav is two
 * places for the active state to disagree, and the first thing anyone notices
 * about a console is a sidebar that highlights the wrong row. */

import type React from "react";
import { Link } from "./router";

interface NavEntry {
  readonly label: string;
  readonly to: string;
}

/* Three, not six in three groups. Attribution was a review queue for a single
 * task, so it belongs on that task; capture health was outcome telemetry, so it
 * belongs under Outcomes; connections and provider keys are both configure-once,
 * so they are Setup. A nav that needs group headings to be legible is a nav with
 * too many rows. */
const NAV: readonly NavEntry[] = [
  { label: "Tasks", to: "/workloads" },
  { label: "Outcomes", to: "/" },
  { label: "Setup", to: "/settings" },
];

export function Shell(props: {
  readonly title: string;
  readonly caption: string;
  readonly current: string;
  readonly navigate: (to: string) => void;
  readonly onSignOut: () => void;
  readonly children: React.ReactNode;
}): React.ReactElement {
  const { title, caption, current, navigate, onSignOut, children } = props;
  return (
    <div className="console vmx-dense">
      <aside className="sidebar">
        <div className="brand sidebar-brand">
          <span className="mark" />
          <span className="m">valuemaxx</span>
        </div>
        <nav className="sidebar-nav">
          {NAV.map((item) => (
            <Link
              key={item.label}
              to={item.to}
              navigate={navigate}
              className={`nav-item nav-link${item.to === current ? " active" : ""}`}
              aria-current={item.to === current ? "page" : undefined}
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <button className="linkish sidebar-out" type="button" onClick={onSignOut}>
          Sign out
        </button>
      </aside>

      <main className="main">
        <header className="topbar">
          <h1 className="topbar-title">{title}</h1>
          <span className="lab">{caption}</span>
        </header>
        <div className="main-body">{children}</div>
      </main>
    </div>
  );
}
