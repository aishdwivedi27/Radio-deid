import { useState, type FormEvent } from "react";
import { login } from "../../api/auth";
import { ApiError, setCsrfToken } from "../../api/http";
import { useSession } from "../../app/session";
import { BrandPanel } from "../../components/brand/BrandPanel";
import { Field } from "../../components/common/Field";
import { Notice } from "../../components/common/Notice";

// SPEC §7: username + password; 5 failures lock the account until an Admin unlocks it (CR-01).
export function LoginPage() {
  const { notice, refresh } = useSession();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const step = await login(username.trim(), password);
      setCsrfToken(step.csrf_token);
      await refresh();
    } catch (err) {
      setPassword("");
      setError(messageFor(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <main id="main" className="page-login">
      <BrandPanel />
      <div className="login-form">
        <h1>Sign in</h1>
        <p className="hint">Use the account your Admin gave you. De-identification Station runs on this computer only.</p>
        {notice ? <Notice tone="info">{notice}</Notice> : null}
        {error ? <Notice tone="bad">{error}</Notice> : null}
        <form className="card" onSubmit={submit} noValidate>
          <Field label="Username" autoComplete="username" value={username} required
            onChange={(e) => setUsername(e.target.value)} />
          <Field label="Password" type="password" autoComplete="current-password" value={password} required
            onChange={(e) => setPassword(e.target.value)} />
          <button className="btn" type="submit" disabled={busy || !username || !password}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </div>
    </main>
  );
}

export function messageFor(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code === "locked") return "This account is locked after 5 failed attempts. Ask an Admin to unlock it.";
    if (err.status === 401) return "Wrong username or password.";
    return err.message;
  }
  return "The local server is not responding. Check that the app is running.";
}
