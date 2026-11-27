import { useState, type FormEvent } from "react";
import type { Account } from "../../api/setup";
import { Field, PASSWORD_HINT } from "../../components/common/Field";

interface Props {
  role: "admin" | "custodian";
  busy: boolean;
  onSubmit: (account: Account) => void;
}

// One setup account. The Custodian must be centre staff, never the consultant (SPEC §2, recorded attestation).
export function AccountForm({ role, busy, onSubmit }: Props) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [repeat, setRepeat] = useState("");
  const [attest, setAttest] = useState(false);
  const custodian = role === "custodian";
  const ready = username.trim().length >= 3 && password.length > 0 && password === repeat && (!custodian || attest);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (ready) onSubmit({ username: username.trim(), password, attest_not_consultant: custodian ? attest : false });
  }

  return (
    <form className="card" onSubmit={submit} noValidate>
      <h2>{custodian ? "Create the Custodian" : "Create the Admin"}</h2>
      <p className="hint">
        {custodian
          ? "The Custodian holds the key and the ethics configuration. It must be a different person from the Admin."
          : "The Admin manages users and technical settings. The Admin cannot hold the key."}
      </p>
      <Field label="Username" autoComplete="username" value={username} hint="3 to 64 characters."
        onChange={(e) => setUsername(e.target.value)} />
      <Field label="Password" type="password" autoComplete="new-password" value={password} hint={PASSWORD_HINT}
        onChange={(e) => setPassword(e.target.value)} />
      <Field label="Repeat password" type="password" autoComplete="new-password" value={repeat}
        aria-invalid={repeat.length > 0 && repeat !== password} onChange={(e) => setRepeat(e.target.value)} />
      {custodian ? (
        <label className="check">
          <input type="checkbox" checked={attest} onChange={(e) => setAttest(e.target.checked)} />
          <span>I confirm the Custodian is a member of the centre&apos;s staff and not the consultant.</span>
        </label>
      ) : null}
      <button className="btn" type="submit" disabled={busy || !ready}>
        {busy ? "Saving…" : custodian ? "Create the Custodian" : "Create the Admin"}
      </button>
    </form>
  );
}
