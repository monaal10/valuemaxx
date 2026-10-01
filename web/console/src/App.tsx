/* Route table and the session gate.
 *
 * One rule holds the whole thing together: a signed-in user without an
 * organization is not finished signing up. They have an identity but no tenant,
 * and every capability call would 401 — so they go to onboarding regardless of
 * which URL they asked for. */

import { deliverBrowserAcquisition } from "./lib/acquisition";
import { capability } from "./lib/api";
import { useCallback, useEffect, useState } from "react";
import {
  type Organization,
  type Session,
  completeSocialSignIn,
  getSession,
  listOrganizations,
  setActiveOrganization,
  signOut,
} from "./lib/auth";
import { Connections } from "./routes/Connections";
import { useRoute } from "./lib/router";
import { Onboarding } from "./routes/Onboarding";
import { Attribution } from "./routes/Attribution";
import { CaptureHealth } from "./routes/CaptureHealth";
import { Outcome } from "./routes/Outcome";
import { Outcomes } from "./routes/Outcomes";
import { Settings } from "./routes/Settings";
import { Workloads } from "./routes/Workloads";
import { SignIn } from "./routes/SignIn";
import { WorkspacePicker } from "./routes/WorkspacePicker";

type Status = "loading" | "anonymous" | "signed-in";

export function App(): React.ReactElement {
  const [path, navigate] = useRoute();
  const [status, setStatus] = useState<Status>("loading");
  const [session, setSession] = useState<Session | null>(null);
  const [organizations, setOrganizations] = useState<readonly Organization[]>([]);

  const refresh = useCallback(async (): Promise<Session | null> => {
    try {
      // Redeem an OAuth return before asking who is signed in — until the verifier
      // is exchanged there is no session to find, and the user bounces to sign-in.
      await completeSocialSignIn();
      const next = await getSession();
      if (next === null) {
        setSession(null);
        setStatus("anonymous");
        return null;
      }

      /* Better Auth hangs `activeOrganizationId` off the SESSION, not the user, so
       * every fresh sign-in starts with none — and a returning user was sent
       * straight back to onboarding to create a SECOND workspace, with their real
       * data invisible behind the first. Day-two retention was zero.
       *
       * So resolve it here. One membership is activated silently; several means we
       * must ask, because picking for them chooses whose data they see. Zero is a
       * genuinely new account and onboarding is right. */
      let resolved: Session | null = next;
      if (next.activeOrganizationId === null) {
        const owned = await listOrganizations().catch((): readonly Organization[] => []);
        setOrganizations(owned);
        const only = owned.length === 1 ? owned[0] : undefined;
        if (only !== undefined) {
          await setActiveOrganization(only.id);
          resolved = await getSession();
        }
      }
      if (resolved?.activeOrganizationId) deliverBrowserAcquisition(resolved.activeOrganizationId, body => capability("record_acquisition", body));
      setSession(resolved);
      setStatus(resolved ? "signed-in" : "anonymous");
      return resolved;
    } catch {
      setStatus("anonymous");
      return null;
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const afterSignIn = useCallback(async () => {
    const next = await refresh();
    navigate(next?.activeOrganizationId ? "/" : "/onboarding");
  }, [refresh, navigate]);

  if (status === "loading") {
    return (
      <div className="boot">
        <span className="m">…</span>
      </div>
    );
  }

  if (status === "anonymous") {
    return (
      <SignIn
        initialMode={path === "/sign-up" ? "sign-up" : "sign-in"}
        onSignedIn={() => void afterSignIn()}
      />
    );
  }

  // Signed in, a member of several workspaces, and none of them active. Choosing
  // one for them would choose whose data they see, so ask.
  if (!session?.activeOrganizationId && organizations.length > 1) {
    return (
      <WorkspacePicker
        organizations={organizations}
        onChoose={(id) => {
          void setActiveOrganization(id).then(() => refresh());
        }}
      />
    );
  }

  /* Onboarding is for a tenantless account, or for someone who asked for it.
   *
   * The path check used to be how a social sign-in got here, because its callbackURL
   * pointed at /onboarding — so every returning GitHub user was walked through setup
   * again. That callback now returns to the root and this decides. The path arm stays
   * so an existing user can deliberately revisit the setup steps. */
  if (!session?.activeOrganizationId || path === "/onboarding") {
    return (
      <Onboarding
        hasOrganization={Boolean(session?.activeOrganizationId)}
        onDone={() => {
          void refresh();
          navigate("/");
        }}
      />
    );
  }

  const onSignOut = () => {
    void signOut().then(() => {
      setSession(null);
      setStatus("anonymous");
      navigate("/sign-in");
    });
  };

  if (path === "/settings") {
    return <Settings navigate={navigate} onSignOut={onSignOut} />;
  }

  if (path === "/attribution") {
    return <Attribution navigate={navigate} onSignOut={onSignOut} />;
  }

  if (path === "/capture") {
    return <CaptureHealth navigate={navigate} onSignOut={onSignOut} />;
  }

  if (path === "/workloads") {
    return <Workloads navigate={navigate} onSignOut={onSignOut} />;
  }

  /* /task/<call site id>. The id is a customer's own path string, so it is
   * encoded on the way in and decoded here rather than pattern-matched. */
  if (path.startsWith("/task/")) {
    return (
      <Workloads
        callSiteId={decodeURIComponent(path.slice("/task/".length))}
        navigate={navigate}
        onSignOut={onSignOut}
      />
    );
  }

  if (path === "/connections") {
    return <Connections navigate={navigate} onSignOut={onSignOut} />;
  }

  // /outcome/<name>. The name is a customer's own string, so it is encoded on the
  // way in and decoded here rather than being pattern-matched.
  if (path.startsWith("/outcome/")) {
    return (
      <Outcome
        name={decodeURIComponent(path.slice("/outcome/".length))}
        navigate={navigate}
        onSignOut={onSignOut}
      />
    );
  }

  return <Outcomes navigate={navigate} onSignOut={onSignOut} />;
}
