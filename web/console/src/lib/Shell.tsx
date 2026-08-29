/* The console frame: sidebar, nav, topbar.
 *
 * Extracted rather than copied into each screen. Two copies of a nav is two
 * places for the active state to disagree, and the first thing anyone notices
 * about a console is a sidebar that highlights the wrong row. */

import type React from "react";
import { Link } from "./router";

interface NavEntry {
  readonly group: string;
  readonly items: readonly { readonly label: string; readonly to?: string }[];
}

/* Items with no `to` are not built yet. They render dim and inert rather than
 * being hidden: showing the shape of the product is useful, and a link that
 * silently does nothing is worse than one that plainly cannot be clicked. */
const NAV: readonly NavEntry[] = [
  {
    group: "Measure",
    items: [
      { label: "Outcomes", to: "/" },
      { label: "Attribution", to: "/attribution" },
      { label: "Connections", to: "/connections" },
    ],
  },
  { group: "Optimize", items: [{ label: "Workloads", to: "/workloads" }] },
  {
    group: "Operate",
    items: [
      { label: "Capture health", to: "/capture" },
      { label: "Settings", to: "/settings" },
    ],
  },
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
          {NAV.map((entry) => (
            <div key={entry.group} className="contents">
              <span className="lab nav-group">{entry.group}</span>
              {entry.items.map((item) =>
                item.to === undefined ? (
                  <span key={item.label} className="nav-item" aria-disabled="true">
                    {item.label}
                  </span>
                ) : (
                  <Link
                    key={item.label}
                    to={item.to}
                    navigate={navigate}
                    className={`nav-item nav-link${item.to === current ? " active" : ""}`}
                    aria-current={item.to === current ? "page" : undefined}
                  >
                    {item.label}
                  </Link>
                ),
              )}
            </div>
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
