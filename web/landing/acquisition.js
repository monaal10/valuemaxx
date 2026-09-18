/* Only bounded labels survive same-origin navigation; no raw URL/referrer is stored. */
const KEY = 'vmx-landing-acquisition-v1';
const TTL = 86400000;
export const SOURCES = ['x', 'linkedin', 'hn', 'producthunt', 'seo', 'direct', 'referral'];
export function validAcquisition(source, campaign) {
  return SOURCES.includes(source) && (campaign === null ||
    (typeof campaign === 'string' && /^[a-z0-9][a-z0-9_-]{0,63}$/.test(campaign)));
}

export function acquisitionContext(href, storage = null, now = 0) {
  try {
    const stored = JSON.parse(storage?.getItem(KEY) ?? 'null');
    if (stored && validAcquisition(stored.source, stored.campaign) && Number.isFinite(stored.capturedAt) &&
        stored.capturedAt <= now && now - stored.capturedAt <= TTL) {
      return {source: stored.source, campaign: stored.campaign};
    }
    storage?.removeItem(KEY);
  } catch { try { storage?.removeItem(KEY); } catch { /* optional */ } }
  const params = new URL(href).searchParams;
  const source = params.get('utm_source');
  const campaign = params.get('utm_campaign');
  if (!validAcquisition(source, campaign)) return null;
  const context = {source, campaign};
  try { storage?.setItem(KEY, JSON.stringify({...context, capturedAt: now})); } catch { /* optional */ }
  return context;
}

export function signupDestination(href, storage = null, now = 0) {
  const destination = new URL('https://app.valuemaxx.dev/sign-up');
  const context = acquisitionContext(href, storage, now);
  if (!context) return destination.href;
  destination.searchParams.set('utm_source', context.source);
  if (context.campaign !== null) destination.searchParams.set('utm_campaign', context.campaign);
  return destination.href;
}

if (typeof document !== 'undefined') {
  let storage = null;
  try { storage = window.sessionStorage; } catch { /* optional */ }
  const destination = signupDestination(window.location.href, storage, Date.now());
  for (const link of document.querySelectorAll('a[href="https://app.valuemaxx.dev/sign-up"]')) {
    link.setAttribute('href', destination);
  }
}
