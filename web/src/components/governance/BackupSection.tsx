import { useState } from "react";
import { downloadBackup, type BackupKind } from "../../api/admin";
import { useAction } from "../../hooks/useAction";
import { ActionNotice } from "../common/ActionNotice";

const TEXT: Record<BackupKind, { title: string; intro: string; button: string }> = {
  key: {
    title: "Back up the key",
    intro: "Save the key to an encrypted USB drive. Make two copies, on two drives kept in two locked places. The consultant must never hold them.",
    button: "Back up key",
  },
  full: {
    title: "Back up the station",
    intro: "Weekly and before every update: the database, the audit log, the key and the settings, in one encrypted file. Save it to an encrypted backup USB drive (not a key backup drive).",
    button: "Back up now",
  },
};

// Encrypted backup download (SPEC §15.4, §15.6; D-054). The station encrypts the file with the passphrase,
// opens it again to verify it, and only then sends it; the browser's save dialog picks the USB drive.
export function BackupSection({ kind }: { kind: BackupKind }) {
  const action = useAction();
  const [password, setPassword] = useState("");
  const [phrase, setPhrase] = useState("");
  const [again, setAgain] = useState("");
  const t = TEXT[kind];
  const id = `bk-${kind}`;
  const mismatch = again.length > 0 && again !== phrase;
  const ready = password.length > 0 && phrase.length >= 12 && again === phrase;
  const clear = () => { setPassword(""); setPhrase(""); setAgain(""); };
  return (
    <section className="card section" aria-labelledby={`${id}-h`}>
      <h2 id={`${id}-h`}>{t.title}</h2>
      <p>{t.intro}</p>
      <div className="form-grid">
        <div className="field"><label htmlFor={`${id}-pp`}>Backup passphrase (12 or more characters)</label>
          <input id={`${id}-pp`} type="password" autoComplete="new-password" value={phrase} onChange={(e) => setPhrase(e.target.value)} /></div>
        <div className="field"><label htmlFor={`${id}-pp2`}>Type the passphrase again</label>
          <input id={`${id}-pp2`} type="password" autoComplete="new-password" value={again} aria-invalid={mismatch}
            onChange={(e) => setAgain(e.target.value)} />
          {mismatch && <p className="hint">The two passphrases are different.</p>}</div>
        <div className="field"><label htmlFor={`${id}-pw`}>Your password</label>
          <input id={`${id}-pw`} type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></div>
      </div>
      <p className="hint">Keep the passphrase in the centre's password register. Without it the backup cannot be opened.</p>
      <ActionNotice action={action} />
      <button type="button" className="btn" disabled={action.busy || !ready}
        onClick={() => action.run(() => downloadBackup(kind, password, phrase),
          (saved) => `Backup verified: ${saved.filename} (SHA-256 ${saved.sha256.slice(0, 16)}…). Choose the USB drive in the save dialog.`).finally(clear)}>
        {t.button}
      </button>
    </section>
  );
}
