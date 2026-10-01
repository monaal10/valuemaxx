/* PostHog, proxied through our own origin.
 *
 * The CSP on this site is `script-src 'self'; connect-src 'self'`. PostHog's own
 * snippet loads its bundle from us-assets.i.posthog.com and sends events to
 * us.i.posthog.com, so under that CSP it is blocked twice over: once fetching the
 * script and again on the first request. Loosening the CSP to name PostHog's
 * domains would work and would also hand every future script on this page a
 * second origin it may talk to.
 *
 * Instead Caddy reverse-proxies /ingest to PostHog, so both the bundle and the
 * events are same-origin and the CSP stays as tight as it was. This also survives
 * tracker blockers that match on the posthog.com hostname.
 *
 * Three guide pages have carried `<script src="/analytics.js">` since they were
 * written. The file did not exist, so every one of them 404'd and the site has
 * never recorded a single pageview. That is what this file fixes.
 */

const PROXY = "/ingest";

const tag = document.querySelector("script[data-posthog-key]");
const key = tag?.dataset.posthogKey;

// No key means someone shipped the tag without the attribute. Say so once in the
// console rather than failing mutely, which is how the 404 went unnoticed.
if (!key) {
  console.warn("valuemaxx analytics: no data-posthog-key on the script tag; not loading");
} else {
  const s = document.createElement("script");
  s.src = `${PROXY}/static/array.js`;
  s.async = true;
  // Analytics must never take the page down with it. A blocked or failed load
  // leaves window.posthog undefined and the page otherwise untouched.
  s.onerror = () => console.warn("valuemaxx analytics: posthog bundle did not load");
  s.onload = () => {
    if (!window.posthog?.init) return;
    window.posthog.init(key, {
      api_host: PROXY,
      ui_host: "https://us.posthog.com",
      defaults: "2025-05-24",
      persistence: "localStorage+cookie",
    });
  };
  document.head.appendChild(s);
}
