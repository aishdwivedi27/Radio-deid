import { useState, type FormEvent } from "react";
import { changePassword } from "../../api/auth";
import { ApiError, setCsrfToken } from "../../api/http";
import { useSession } from "../../app/session";
import { Field, PASSWORD_HINT } from "../../components/common/Field";
import { Notice } from "../../components/common/Notice";

// A temporary password must be changed before anything else (SPEC §7).
export function PasswordChangePage() {
  const { me, refresh, signOut } = useSession();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [repeat, setRepeat] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const mismatch = repeat.length > 0 && next !== repeat;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (next !== repeat) return;
    setBusy(true);
    setError(null);
    try {
      const step = await changePassword(current, next);
      setCsrfToken(step.csrf_token);
      await refresh("Password changed.");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The local server is not responding.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main id="main" className="page-narrow">
      <h1>Choose a new password</h1>
      <p>
        Signed in as <strong>{me?.username}</strong> with a temporary password. Choose your own password to go on.
      </p>
      {error ? <Notice tone="bad">{error}</Notice> : null}
      <form className="card" onSubmit={submit} noValidate>
        <Field label="Temporary password" type="password" autoComplete="current-password" value={current}
          onChange={(e) => setCurrent(e.target.value)} />
        <Field label="New password" type="password" autoComplete="new-password" hint={PASSWORD_HINT} value={next}
          onChange={(e) => setNext(e.target.value)} />
        <Field label="Repeat new password" type="password" autoComplete="new-password" value={repeat}
          aria-invalid={mismatch} onChange={(e) => setRepeat(e.target.value)} />
        {mismatch ? <Notice tone="warn">The two new passwords do not match.</Notice> : null}
        <div className="actions">
          <button className="btn" type="submit" disabled={busy || !current || !next || next !== repeat}>
            {busy ? "Saving…" : "Change password"}
          </button>
          <button className="btn btn-secondary" type="button" onClick={() => void signOut()}>
            Sign out
          </button>
        </div>
      </form>
    </main>
  );
}
