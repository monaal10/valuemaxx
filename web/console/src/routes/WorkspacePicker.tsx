/* Which workspace?
 *
 * Only reachable when someone belongs to more than one and none is active — which
 * is every sign-in after the first, because Better Auth hangs the active
 * organization off the SESSION rather than the user.
 *
 * We ask rather than pick. Choosing for them chooses whose data they see, and the
 * backend takes the same position: a session it cannot place in exactly one
 * organization is refused rather than defaulted. */

import type { Organization } from "../lib/auth";

export function WorkspacePicker(props: {
  readonly organizations: readonly Organization[];
  readonly onChoose: (organizationId: string) => void;
}): React.ReactElement {
  const { organizations, onChoose } = props;
  return (
    <div className="auth">
      <div className="auth-card panel">
        <div className="brand">
          <span className="mark" />
          <span className="m">valuemaxx</span>
        </div>
        <h1 className="auth-title">Choose a workspace</h1>
        <p className="auth-sub">
          You belong to more than one. Everything you see is scoped to the one you
          pick.
        </p>
        <div className="picker">
          {organizations.map((organization) => (
            <button
              className="picker-row"
              type="button"
              key={organization.id}
              onClick={() => onChoose(organization.id)}
            >
              <span>{organization.name}</span>
              <span className="lab">→</span>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
