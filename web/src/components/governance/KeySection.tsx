import { useState } from "react";
import { backupKey, getFingerprint, rotateKey } from "../../api/admin";
import { useApi } from "../../hooks/useApi";
import { useAction } from "../../hooks/useAction";
import { ActionNotice } from "../common/ActionNotice";
import { ErrorNotice } from "../common/Notice";

// The centre's key (SPEC §7, CR-01): fingerprint, backup (password typed again) and rotation (type ROTATE and
// the password). Both requests are audited; the station answers when the feature is not available yet.
export function KeySection() {
  const fp = useApi(getFingerprint);
  const backup = useAction();
  const rotate = useAction();
  const [pw1, setPw1] = useState("");
  const [pw2, setPw2] = useState("");
  const [typed, setTyped] = useState("");
  return (
    <>
      <section className="card section" aria-labelledby="key-h">
        <h2 id="key-h">Key</h2>
        <ErrorNotice error={fp.error} />
        <p>Fingerprint: <span className="mono">{fp.data?.key_fingerprint ?? "…"}</span></p>
        <p className="hint">The same fingerprint is written into every record. Compare it with the one on your key backup.</p>
      </section>
      <section className="card section" aria-labelledby="kb-h">
        <h2 id="kb-h">Back up the key</h2>
        <div className="field"><label htmlFor="kb-pw">Your password</label>
          <input id="kb-pw" type="password" autoComplete="current-password" value={pw1} onChange={(e) => setPw1(e.target.value)} /></div>
        <ActionNotice action={backup} />
        <button type="button" className="btn" disabled={backup.busy || !pw1}
          onClick={() => backup.run(() => backupKey(pw1), () => "Key backup done.").finally(() => setPw1(""))}>Back up key</button>
      </section>
      <section className="card section" aria-labelledby="kr-h">
        <h2 id="kr-h">Rotate the key</h2>
        <p>Rotation changes every future Record ID and Patient code. Records already finalised keep theirs.</p>
        <div className="form-grid">
          <div className="field"><label htmlFor="kr-c">Type ROTATE to confirm</label>
            <input id="kr-c" value={typed} autoComplete="off" onChange={(e) => setTyped(e.target.value)} /></div>
          <div className="field"><label htmlFor="kr-pw">Your password</label>
            <input id="kr-pw" type="password" autoComplete="current-password" value={pw2} onChange={(e) => setPw2(e.target.value)} /></div>
        </div>
        <ActionNotice action={rotate} />
        <button type="button" className="btn btn-danger" disabled={rotate.busy || typed !== "ROTATE" || !pw2}
          onClick={() => rotate.run(() => rotateKey(pw2, typed), () => "Key rotated.").finally(() => { setPw2(""); setTyped(""); })}>Rotate key</button>
      </section>
    </>
  );
}
