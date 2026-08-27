/* Route table and the session gate.
 *
 * One rule holds the whole thing together: a signed-in user without an
 * organization is not finished signing up. They have an identity but no tenant,
 * and every capability call would 401 — so they go to onboarding regardless of
 * which URL they asked for. */

import { useCallback, useEffect, useState } from "react";
import { type Session, getSession, signOut } from "./lib/auth";
import { useRoute } from "./lib/router";
import { Onboarding } from "./routes/Onboarding";
import { Attribution } from "./routes/Attribution";
import { CaptureHealth } from "./routes/CaptureHealth";
import { Outcome } from "./routes/Outcome";
import { Outcomes } from "./routes/Outcomes";
import { Settings } from "./routes/Settings";
import { Workloads } from "./routes/Workloads";
import { SignIn } from "./routes/SignIn";

type Status = "loading" | "anonymous" | "signed-in";

export function App(): React.ReactElement {
  const [path, navigate] = useRoute();
  const [status, setStatus] = useState<Status>("loading");
  const [session, setSession] = useState<Session | null>(null);

  const refresh = useCallback(async (): Promise<Session | null> => {
    try {
      const next = await getSession();
      setSession(next);
      setStatus(next ? "signed-in" : "anonymous");
      return next;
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

  // Signed in but tenantless: onboarding is the only sensible destination.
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
