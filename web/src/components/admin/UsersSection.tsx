import { useState, type FormEvent } from "react";
import {
  ADMIN_ROLES, createUser, listUsers, resetPassword, setDisabled, setRoles, unlockUser, type UserRow,
} from "../../api/admin";
import { useApi } from "../../hooks/useApi";
import { useAction } from "../../hooks/useAction";
import { ActionNotice } from "../common/ActionNotice";
import { ErrorNotice, Notice } from "../common/Notice";

// Users (SPEC §2, §7): create with a temporary password shown once, change roles (never Custodian), disable,
// enable, unlock and reset. Every change is audited by the station.
export function UsersSection() {
  const users = useApi(listUsers);
  const act = useAction();
  const [secret, setSecret] = useState<{ username: string; password: string } | null>(null);

  async function reset(u: UserRow) {
    const r = await act.run(() => resetPassword(u.id), () => `Temporary password set for ${u.username}.`);
    if (r) setSecret({ username: u.username, password: r.temporary_password });
    users.reload();
  }
  const change = (call: () => Promise<unknown>, msg: string) => act.run(call, () => msg).then(() => users.reload());

  return (
    <>
      <NewUserForm onCreated={(username, password) => { setSecret({ username, password }); users.reload(); }} />
      {secret ? <TemporaryPassword {...secret} onDone={() => setSecret(null)} /> : null}
      <ActionNotice action={act} />
      <ErrorNotice error={users.error} />
      <div className="table-wrap card">
        <table>
          <caption className="visually-hidden">Users</caption>
          <thead>
            <tr><th scope="col">Username</th><th scope="col">Roles</th><th scope="col">Status</th><th scope="col">Actions</th></tr>
          </thead>
          <tbody>
            {(users.data ?? []).map((u) => (
              <tr key={u.id}>
                <td>{u.username}{u.is_consultant ? <span className="hint"> (consultant)</span> : null}</td>
                <td><RoleEditor user={u} onSave={(roles) => change(() => setRoles(u.id, roles), `Roles saved for ${u.username}.`)} /></td>
                <td>
                  {u.disabled ? <span className="chip chip-bad">disabled</span> : <span className="chip chip-ok">active</span>}
                  {u.locked ? <span className="chip chip-warn"> locked</span> : null}
                  {u.must_change_password ? <span className="hint"> must change password</span> : null}
                </td>
                <td className="row-actions">
                  <button type="button" className="btn btn-secondary" disabled={act.busy}
                    aria-label={`${u.disabled ? "Enable" : "Disable"} ${u.username}`}
                    onClick={() => change(() => setDisabled(u.id, !u.disabled), `${u.username} ${u.disabled ? "enabled" : "disabled"}.`)}>
                    {u.disabled ? "Enable" : "Disable"}
                  </button>
                  {u.locked ? (
                    <button type="button" className="btn btn-secondary" disabled={act.busy} aria-label={`Unlock ${u.username}`}
                      onClick={() => change(() => unlockUser(u.id), `${u.username} unlocked.`)}>
                      Unlock
                    </button>
                  ) : null}
                  <button type="button" className="btn btn-secondary" disabled={act.busy} aria-label={`Reset password for ${u.username}`} onClick={() => reset(u)}>
                    Reset password
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}

function RoleEditor({ user, onSave }: { user: UserRow; onSave: (roles: string[]) => void }) {
  const [roles, setLocal] = useState(user.roles);
  const custodian = user.roles.includes("custodian");
  if (custodian) return <span>custodian <span className="hint">(granted by a Custodian)</span></span>;
  const changed = [...roles].sort().join() !== [...user.roles].sort().join();
  return (
    <fieldset className="role-set">
      <legend className="visually-hidden">Roles of {user.username}</legend>
      {ADMIN_ROLES.map((r) => (
        <label key={r} className="check">
          <input type="checkbox" checked={roles.includes(r)}
            onChange={(e) => setLocal(e.target.checked ? [...roles, r] : roles.filter((x) => x !== r))} />
          {r}
        </label>
      ))}
      {changed ? <button type="button" className="btn" disabled={!roles.length} onClick={() => onSave(roles)}>Save roles</button> : null}
    </fieldset>
  );
}

function NewUserForm({ onCreated }: { onCreated: (username: string, password: string) => void }) {
  const [username, setUsername] = useState("");
  const [roles, setLocal] = useState<string[]>([]);
  const [consultant, setConsultant] = useState(false);
  const act = useAction();
  async function submit(e: FormEvent) {
    e.preventDefault();
    const r = await act.run(() => createUser(username.trim(), roles, consultant), (x) => `User ${x.user.username} created.`);
    if (r) {
      onCreated(r.user.username, r.temporary_password);
      setUsername("");
      setLocal([]);
      setConsultant(false);
    }
  }
  return (
    <form className="card section" onSubmit={submit} aria-labelledby="nu-h">
      <h2 id="nu-h">New user</h2>
      <div className="field">
        <label htmlFor="nu-name">Username</label>
        <input id="nu-name" value={username} autoComplete="off" onChange={(e) => setUsername(e.target.value)} />
      </div>
      <fieldset className="role-set">
        <legend>Roles</legend>
        {ADMIN_ROLES.map((r) => (
          <label key={r} className="check">
            <input type="checkbox" checked={roles.includes(r)}
              onChange={(e) => setLocal(e.target.checked ? [...roles, r] : roles.filter((x) => x !== r))} />
            {r}
          </label>
        ))}
      </fieldset>
      <label className="check">
        <input type="checkbox" checked={consultant} onChange={(e) => setConsultant(e.target.checked)} />
        External consultant (can never become Custodian)
      </label>
      <ActionNotice action={act} />
      <button type="submit" className="btn" disabled={act.busy || !username.trim() || !roles.length}>Create user</button>
    </form>
  );
}

function TemporaryPassword({ username, password, onDone }: { username: string; password: string; onDone: () => void }) {
  return (
    <Notice tone="warn">
      <p>
        Temporary password for <strong>{username}</strong>: <code className="mono">{password}</code>
      </p>
      <p>Give it to the user in person. It is shown only now; they must change it at first sign-in.</p>
      <button type="button" className="btn btn-secondary" onClick={onDone}>I have noted it</button>
    </Notice>
  );
}
