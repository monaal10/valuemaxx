/**
 * Arm addressing: which side of a comparison a request belongs to, read from its path.
 *
 * The eval runner's only lever over a customer's harness is the ENVIRONMENT it launches
 * the command in. Every SDK reads its base URL from an env var (`OPENAI_BASE_URL`,
 * `ANTHROPIC_BASE_URL`, ...); none defines one for "attach this header to every
 * request". So the arm rides in the URL, which is the one thing the runner can set
 * without reaching into code it does not own:
 *
 *     https://<gateway>/x/<job_token>/<variant>/openai/v1/chat/completions
 *
 * `x-vmx-experiment` / `x-vmx-variant` remain the mechanism for a host running its own
 * experiment inside its application, where it DOES control the client. The runner is
 * the one caller that cannot set them.
 *
 * The token is short-lived and scoped to one experiment, so the address is also the
 * authorization — which is why a malformed arm segment returns `undefined` and the
 * request is refused, rather than falling through to a plain proxy that would serve it
 * unmeasured.
 */

/** A plain identifier: no dots, no slashes, no escapes, so no traversal. */
const SEGMENT = /^[A-Za-z0-9_-]+$/;

export interface ArmAddress {
  readonly jobToken: string;
  readonly variant: string;
  /** The pathname with the arm segment removed — what provider routing sees. */
  readonly rest: string;
}

/** Read `/x/<token>/<variant>/<provider path>`; `undefined` for ordinary traffic. */
export function readArmAddress(pathname: string): ArmAddress | undefined {
  if (!pathname.startsWith("/x/")) return undefined;
  const parts = pathname.split("/");
  if (parts.length < 5) return undefined;
  const jobToken = parts[2] ?? "";
  const variant = parts[3] ?? "";
  if (!SEGMENT.test(jobToken) || !SEGMENT.test(variant)) return undefined;
  const rest = `/${parts.slice(4).join("/")}`;
  if (rest === "/") return undefined;
  return { jobToken, variant, rest };
}
