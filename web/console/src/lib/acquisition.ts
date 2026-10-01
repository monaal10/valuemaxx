/* Campaign labels only. Never persist a URL, referrer, email, auth token or cookie.
 * sessionStorage survives the OAuth round trip in this tab; a 24h TTL bounds it. */
type Source = "x" | "linkedin" | "hn" | "producthunt" | "seo" | "direct" | "referral";
type Receipt = { source: Source; campaign: string | null };
type Delivery = Receipt & { expected_organization_id: string };
type Context = Receipt & { capturedAt: number; organizationId?: string };
type StoragePort = Pick<Storage, "getItem" | "setItem" | "removeItem">;
const KEY = "vmx-acquisition-v1";
const TTL = 86400000;
const SOURCES: readonly string[] = ["x", "linkedin", "hn", "producthunt", "seo", "direct", "referral"];

function read(storage: StoragePort, now: number): Context | null {
  const raw = storage.getItem(KEY);
  if (!raw) return null;
  let value: unknown;
  try { value = JSON.parse(raw); } catch { storage.removeItem(KEY); return null; }
  if (typeof value !== "object" || value === null) return null;
  const item = value as Record<string, unknown>;
  if (typeof item.source !== "string" || !SOURCES.includes(item.source) ||
      typeof item.capturedAt !== "number" || item.capturedAt > now || now - item.capturedAt > TTL ||
      (item.campaign !== null && (typeof item.campaign !== "string" || !/^[a-z0-9][a-z0-9_-]{0,63}$/.test(item.campaign)))) {
    storage.removeItem(KEY);
    return null;
  }
  const context: Context = { source: item.source as Source, campaign: item.campaign, capturedAt: item.capturedAt };
  if (typeof item.organizationId === "string") context.organizationId = item.organizationId;
  return context;
}

/** Capture only a valid first campaign; absent data stays unknown. */
export function captureAcquisition(href: string, storage: StoragePort, now: number): void {
  try {
    if (read(storage, now)) return;
    const params = new URL(href).searchParams;
    const source = params.get("utm_source");
    if (!source || !SOURCES.includes(source)) return;
    const campaign = params.get("utm_campaign");
    if (campaign !== null && !/^[a-z0-9][a-z0-9_-]{0,63}$/.test(campaign)) return;
    storage.setItem(KEY, JSON.stringify({ source, campaign, capturedAt: now }));
  } catch { /* Restricted storage must never break authentication. */ }
}

/** Bind context only after this tab successfully creates a new organization. */
export function bindAcquisition(storage: StoragePort, organizationId: string, now: number): void {
  try {
    const context = read(storage, now);
    if (!context || context.organizationId) return;
    storage.setItem(KEY, JSON.stringify({ ...context, organizationId }));
  } catch { /* Signup remains independent of optional provenance. */ }
}

/** Retry only for the organization created in this tab; never claim returning users. */
export async function deliverAcquisition(storage: StoragePort, send: (body: Delivery) => Promise<unknown>, now: number, organizationId: string): Promise<void> {
  try {
    const context = read(storage, now);
    if (!context || context.organizationId !== organizationId) return;
    await send({ source: context.source, campaign: context.campaign, expected_organization_id: organizationId });
    storage.removeItem(KEY);
  } catch { /* Keep the bounded context for the next authenticated refresh. */ }
}

/** Browser adapter catches even access to disabled sessionStorage itself. */
export function captureBrowserAcquisition(): void {
  try { captureAcquisition(window.location.href, window.sessionStorage, Date.now()); } catch { /* optional */ }
}

/** Browser adapter binds a newly-created organization without delaying signup. */
export function bindBrowserAcquisition(organizationId: string): void {
  try { bindAcquisition(window.sessionStorage, organizationId, Date.now()); } catch { /* optional */ }
}

/** Browser adapter submits only after the authenticated organization is active. */
export function deliverBrowserAcquisition(organizationId: string, send: (body: Delivery) => Promise<unknown>): void {
  try { void deliverAcquisition(window.sessionStorage, send, Date.now(), organizationId); } catch { /* optional */ }
}
