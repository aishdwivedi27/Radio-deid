import { useEffect, useState } from "react";
import { ApiError } from "../../api/http";
import { createAccount, createKey, getSetup, type SetupStep } from "../../api/setup";
import { useSession } from "../../app/session";
import { Notice } from "../../components/common/Notice";
import { AccountForm } from "./AccountForm";

const STEPS: { step: SetupStep; label: string }[] = [
  { step: "admin", label: "Admin account" },
  { step: "custodian", label: "Custodian account" },
  { step: "key", label: "Secret key" },
];

// First run (SPEC §7, §15.5): the Admin, then the Custodian (a different person), then the Custodian creates
// the key. The app then starts in pre-approval mode. Setup is closed for good afterwards (410).
export function SetupPage() {
  const { refresh } = useSession();
  const [step, setStep] = useState<SetupStep | null>(null);
  const [fingerprint, setFingerprint] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getSetup()
      .then((s) => setStep(s.next_step))
      .catch(() => setError("The local server is not responding."));
  }, []);

  async function run(action: () => Promise<SetupStep>) {
    setBusy(true);
    setError(null);
    try {
      setStep(await action());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The local server is not responding.");
    } finally {
      setBusy(false);
    }
  }

  const makeKey = () =>
    run(async () => {
      const res = await createKey();
      setFingerprint(res.key_fingerprint);
      return "done";
    });

  return (
    <main id="main" className="page-narrow">
      <h1>First-run setup</h1>
      <ol className="steps" aria-label="Setup steps">
        {STEPS.map((s, i) => (
          <li key={s.step} aria-current={s.step === step ? "step" : undefined}>
            {i + 1}. {s.label}
          </li>
        ))}
      </ol>
      {error ? <Notice tone="bad">{error}</Notice> : null}
      {step === "admin" || step === "custodian" ? (
        <AccountForm
          key={step}
          role={step}
          busy={busy}
          onSubmit={(account) => run(async () => (await createAccount(step, account)).next_step)}
        />
      ) : null}
      {step === "key" ? (
        <section className="card">
          <h2>Custodian: create the secret key</h2>
          <p>
            The key makes every de-identification number. Data made with it is pseudonymised, not anonymised: whoever
            holds the key can link records back to the centre&apos;s IDs. Only the Custodian holds it.
          </p>
          <button className="btn" type="button" disabled={busy} onClick={() => void makeKey()}>
            {busy ? "Creating…" : "Create the key"}
          </button>
        </section>
      ) : null}
      {step === "done" ? <SetupDone fingerprint={fingerprint} onContinue={() => void refresh()} /> : null}
    </main>
  );
}

function SetupDone({ fingerprint, onContinue }: { fingerprint: string | null; onContinue: () => void }) {
  return (
    <section className="card">
      <h2>Setup complete</h2>
      {fingerprint ? (
        <p>
          Key fingerprint: <code>{fingerprint}</code>
        </p>
      ) : null}
      <Notice tone="warn">
        Back up the key now to an encrypted USB drive and lock it away. Without it, the same studies cannot get the
        same IDs again. After signing in as the Custodian, open Governance, then Key, then Back up key, and save a
        copy to each of two encrypted USB drives (installation guide C5).
      </Notice>
      <Notice tone="info">The app starts in pre-approval mode: synthetic data only until the ethics approval is recorded.</Notice>
      <button className="btn" type="button" onClick={onContinue}>
        Go to sign in
      </button>
    </section>
  );
}
