/* Boot the hero figure.
 *
 * A file rather than an inline <script type="module"> on purpose: the page's CSP
 * is `script-src 'self'`, which blocks inline execution outright. As an inline
 * block this ran fine from the filesystem and silently did nothing in production —
 * the figure rendered as an empty frame captioned RUNNING, which is worse than no
 * figure at all. Hashing the inline script into the CSP would work until the next
 * time anyone edited it.
 */

import { mountField } from "./field.js";

/* The rollout bars grow when their section is reached.
 *
 * `once: true` on the observer rather than a toggle: a bar that re-animated every
 * time it scrolled past would read as a loading state, and this is a finished fact
 * about how a rollout widens, not something still happening. */
function revealOnce(selector) {
  const el = document.querySelector(selector);
  if (!el) return;
  if (!("IntersectionObserver" in window)) {
    el.classList.add("is-on");
    return;
  }
  const observer = new IntersectionObserver(
    (entries) => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add("is-on");
        observer.unobserve(entry.target);
      }
    },
    { threshold: 0.4 },
  );
  observer.observe(el);
}

revealOnce(".ramp");

mountField(
  document.getElementById("vmx-field"),
  document.getElementById("vmx-cap"),
  document.getElementById("vmx-sub"),
);
