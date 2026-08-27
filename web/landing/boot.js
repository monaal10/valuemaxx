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

mountField(
  document.getElementById("vmx-field"),
  document.getElementById("vmx-cap"),
  document.getElementById("vmx-sub"),
);
