/* Sign in and sign up.
 *
 * Three ways in, and the order on screen is deliberate: Google and GitHub first
 * because most engineers already have one and it is one click, email underneath
 * because it is the one that always works — a customer's org may block OAuth
 * apps entirely, and "sign in with Google" is useless to them.
 *
 * The form is one component in two modes rather than two pages. The fields are
 * the same, the failure states are the same, and splitting them means fixing every
 * error-handling bug twice. */

import { useState } from "react";
import {
  AuthError,
  signInEmail,
  signInSocial,
  signUpEmail,
} from "../lib/auth";

type Mode = "sign-in" | "sign-up";

export function SignIn({
  initialMode,
  onSignedIn,
}: {
  initialMode: Mode;
  onSignedIn: () => void;
}): React.ReactElement {
  const [mode, setMode] = useState<Mode>(initialMode);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState<null | "email" | "google" | "github">(null);
  const [error, setError] = useState<string | null>(null);

  const signingUp = mode === "sign-up";

  async function submitEmail(event: React.FormEvent): Promise<void> {
    event.preventDefault();
    setError(null);
    setBusy("email");
    try {
      if (signingUp) {
        await signUpEmail({ email, password, name: name.trim() || email.split("@")[0] || "" });
      } else {
        await signInEmail({ email, password });
      }
      onSignedIn();
    } catch (err) {
      // Never leak whether the address exists. "Wrong password" on an unknown
      // account is an account-enumeration oracle.
      setError(
        err instanceof AuthError && err.status < 500
          ? signingUp
            ? err.message
            : "That email and password do not match."
          : "Something went wrong on our side. Try again.",
      );
    } finally {
      setBusy(null);
    }
  }

  async function social(provider: "google" | "github"): Promise<void> {
    setError(null);
    setBusy(provider);
    try {
      /* Return to the ROOT, not to /onboarding.
       *
       * A social sign-in cannot know whether the person coming back is new. Sending
       * every one of them to /onboarding walked returning users through setup again,
       * with a workspace and captured spend they already had. App resolves the session
       * and decides: no organization means onboarding, an organization means the
       * console. */
      window.location.href = await signInSocial(provider, `${window.location.origin}/`);
    } catch {
      setError(`Could not reach ${provider}. Try email instead.`);
      setBusy(null);
    }
  }

  return (
    <div className="auth-page grid-bg">
      <div className="auth-card panel panel-strong">
        <div className="auth-head">
          <span className="mark" />
          <span className="m auth-brand">valuemaxx</span>
        </div>

        <div className="auth-body">
          <h1 className="auth-title">
            {signingUp ? "Start measuring" : "Welcome back"}
          </h1>
          <p className="auth-sub">
            {signingUp
              ? "Your first cost-per-outcome figure is about five minutes away."
              : "Sign in to your console."}
          </p>

          <div className="auth-providers">
            <button
              type="button"
              className="btn btn-md provider"
              disabled={busy !== null}
              onClick={() => void social("google")}
            >
              <svg width="16" height="16" viewBox="0 0 18 18" aria-hidden="true">
                <path fill="currentColor" d="M17.6 9.2c0-.6-.05-1.2-.16-1.8H9v3.4h4.84a4.14 4.14 0 0 1-1.8 2.72v2.26h2.92c1.7-1.57 2.68-3.88 2.68-6.58Z" />
                <path fill="currentColor" d="M9 18c2.43 0 4.47-.8 5.96-2.18l-2.92-2.26c-.81.54-1.85.86-3.04.86-2.34 0-4.32-1.58-5.03-3.7H.95v2.33A9 9 0 0 0 9 18Z" opacity=".75" />
                <path fill="currentColor" d="M3.97 10.72a5.4 5.4 0 0 1 0-3.44V4.95H.95a9 9 0 0 0 0 8.1l3.02-2.33Z" opacity=".5" />
                <path fill="currentColor" d="M9 3.58c1.32 0 2.5.45 3.44 1.35l2.58-2.59C13.46.9 11.43 0 9 0A9 9 0 0 0 .95 4.95l3.02 2.33C4.68 5.16 6.66 3.58 9 3.58Z" opacity=".85" />
              </svg>
              <span>{busy === "google" ? "Redirecting…" : "Continue with Google"}</span>
            </button>

            <button
              type="button"
              className="btn btn-md provider"
              disabled={busy !== null}
              onClick={() => void social("github")}
            >
              <svg width="16" height="16" viewBox="0 0 16 16" aria-hidden="true">
                <path fill="currentColor" d="M8 0C3.58 0 0 3.58 0 8a8 8 0 0 0 5.47 7.59c.4.07.55-.17.55-.38v-1.34c-2.23.48-2.7-1.07-2.7-1.07-.36-.93-.89-1.18-.89-1.18-.73-.5.05-.49.05-.49.8.06 1.23.83 1.23.83.72 1.23 1.88.87 2.34.67.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.83-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82a7.6 7.6 0 0 1 4 0c1.53-1.03 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.52.56.83 1.28.83 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48v2.2c0 .21.15.46.55.38A8 8 0 0 0 16 8c0-4.42-3.58-8-8-8Z" />
              </svg>
              <span>{busy === "github" ? "Redirecting…" : "Continue with GitHub"}</span>
            </button>
          </div>

          <div className="auth-or">
            <span className="rule" />
            <span className="lab">or</span>
            <span className="rule" />
          </div>

          <form className="auth-form" onSubmit={(e) => void submitEmail(e)}>
            {signingUp && (
              <label className="field">
                <span className="lab">Your name</span>
                <input
                  className="input"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  autoComplete="name"
                  placeholder="Ada Lovelace"
                />
              </label>
            )}

            <label className="field">
              <span className="lab">Work email</span>
              <input
                className="input"
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="email"
                placeholder="you@company.com"
              />
            </label>

            <label className="field">
              <span className="lab">Password</span>
              <input
                className="input"
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={signingUp ? "new-password" : "current-password"}
                placeholder={signingUp ? "at least 8 characters" : ""}
              />
            </label>

            {error !== null && (
              <p className="auth-error" role="alert">
                {error}
              </p>
            )}

            <button type="submit" className="btn btn-solid btn-md" disabled={busy !== null}>
              <span>
                {busy === "email"
                  ? "Working…"
                  : signingUp
                    ? "Create account"
                    : "Sign in"}
              </span>
            </button>
          </form>

          <p className="auth-switch">
            {signingUp ? "Already have an account?" : "No account yet?"}{" "}
            <button
              type="button"
              className="linkish"
              onClick={() => {
                setMode(signingUp ? "sign-in" : "sign-up");
                setError(null);
              }}
            >
              {signingUp ? "Sign in" : "Create one"}
            </button>
          </p>
        </div>
      </div>

      <p className="auth-foot lab">
        Your provider keys are never stored &middot; prompts are not retained by default
      </p>
    </div>
  );
}
