/* The Neon Auth (Better Auth) client.
 *
 * Everything goes through `/api/auth/*` on our own origin rather than straight at
 * the Neon hostname. That is not a preference: cookies from the Neon host would be
 * third-party, which Safari blocks and Chrome is removing, so direct calls would
 * fail to establish a session for a large share of users with nothing in the
 * console to explain it. The backend proxies and rewrites the cookie domain.
 *
 * Written as plain fetch rather than pulling in the Better Auth SDK. The surface we
 * need is six endpoints, and a client library would couple our build to their
 * release cadence for no benefit at this size. */

const BASE = "/api/auth";

export interface AuthUser {
  readonly id: string;
  readonly email: string;
  readonly name: string | null;
  readonly emailVerified: boolean;
}

export interface Organization {
  readonly id: string;
  readonly name: string;
  readonly slug: string;
}

export interface Session {
  readonly user: AuthUser;
  readonly activeOrganizationId: string | null;
}

export class AuthError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "AuthError";
  }
}

async function call<T>(path: string, body?: unknown, method = "POST"): Promise<T> {
  const response = await fetch(`${BASE}${path}`, {
    method,
    headers: body === undefined ? {} : { "content-type": "application/json" },
    // Same-origin, but explicit: without this the session cookie is not sent and
    // every authenticated call silently reads as logged out.
    credentials: "include",
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });

  const text = await response.text();
  const parsed: unknown = text ? JSON.parse(text) : null;

  if (!response.ok) {
    const message =
      parsed && typeof parsed === "object" && "message" in parsed
        ? String((parsed as { message: unknown }).message)
        : `request failed (${response.status})`;
    throw new AuthError(message, response.status);
  }
  return parsed as T;
}

/** The current session, or null when signed out. */
/* Neon Auth's OAuth return.
 *
 * The provider round trip does NOT come back with a session cookie. It comes back
 * to our callbackURL with a one-time verifier in the query string, and the session
 * only exists once that verifier is presented to `get-session` on OUR origin — that
 * request is what turns Neon's Set-Cookie into a first-party cookie here.
 *
 * Miss this and the flow looks like it worked: the provider says yes, the browser
 * lands back on the console, and the user is anonymous, so they are shown sign-in
 * again with no error anywhere to explain it. */
export const SESSION_VERIFIER_PARAM = "neon_auth_session_verifier";

export async function completeSocialSignIn(): Promise<void> {
  const url = new URL(window.location.href);
  const verifier = url.searchParams.get(SESSION_VERIFIER_PARAM);
  if (verifier === null) return;

  try {
    await call(
      `/get-session?${SESSION_VERIFIER_PARAM}=${encodeURIComponent(verifier)}`,
      undefined,
      "GET",
    );
  } catch {
    // A spent or expired verifier just means no session; the app will show
    // sign-in. Throwing here would replace that with a blank error screen.
  } finally {
    // The verifier is single-use. Leaving it in the URL means a refresh replays a
    // spent token, which fails and reads to the user as a broken account.
    url.searchParams.delete(SESSION_VERIFIER_PARAM);
    window.history.replaceState({}, "", url.toString());
  }
}

export async function getSession(): Promise<Session | null> {
  const raw = await call<{
    user?: AuthUser;
    session?: { activeOrganizationId?: string | null };
  } | null>("/get-session", undefined, "GET");

  if (!raw?.user) return null;
  return {
    user: raw.user,
    activeOrganizationId: raw.session?.activeOrganizationId ?? null,
  };
}

export async function signUpEmail(input: {
  email: string;
  password: string;
  name: string;
}): Promise<void> {
  await call("/sign-up/email", input);
}

export async function signInEmail(input: {
  email: string;
  password: string;
}): Promise<void> {
  await call("/sign-in/email", input);
}

/** Start an OAuth flow. Returns the URL to send the browser to. */
export async function signInSocial(
  provider: "google" | "github",
  callbackURL: string,
): Promise<string> {
  const raw = await call<{ url?: string }>("/sign-in/social", { provider, callbackURL });
  if (!raw.url) throw new AuthError("provider did not return a redirect url", 502);
  return raw.url;
}

export async function signOut(): Promise<void> {
  await call("/sign-out", {});
}

export async function listOrganizations(): Promise<readonly Organization[]> {
  const raw = await call<readonly Organization[] | null>("/organization/list", undefined, "GET");
  return raw ?? [];
}

/** Create the organization that becomes the valuemaxx tenant. */
export async function createOrganization(name: string): Promise<Organization> {
  return call<Organization>("/organization/create", { name, slug: slugify(name) });
}

export async function setActiveOrganization(organizationId: string): Promise<void> {
  await call("/organization/set-active", { organizationId });
}

/* The slug namespace is GLOBAL across every tenant, and a collision is a 400.
 *
 * Deriving it from the name alone meant the second team anywhere called "Acme"
 * could not create a workspace — and the error said their name was taken, when
 * what was actually taken was a slug in a namespace they cannot see and did not
 * choose. Name roulette is a miserable first thirty seconds of a product.
 *
 * So the suffix is unconditional rather than a retry-on-conflict: it removes the
 * collision instead of handling it, and nothing in the console ever shows a slug,
 * so there is no nice-URL case to preserve. */
function slugify(name: string): string {
  const base = name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 32);
  const suffix = crypto.randomUUID().replace(/-/g, "").slice(0, 8);
  return base ? `${base}-${suffix}` : `org-${suffix}`;
}
