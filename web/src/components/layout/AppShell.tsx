import { useEffect, useState, type ReactNode } from "react";
import { isCurrent, visibleNav } from "../../app/nav";
import { useSession } from "../../app/session";
import { Logo } from "../brand/Logo";
import { PreApprovalBanner } from "../PreApprovalBanner";
import "./shell.css";

// Header, pre-approval banner (every page, SPEC §4.1), role-filtered navigation and the main landmark.
export function AppShell({ path, children }: { path: string; children: ReactNode }) {
  const { me, status, signOut } = useSession();
  const [open, setOpen] = useState(false);
  const items = visibleNav(me?.permissions ?? []);
  // A new screen removes the control that had focus; start the keyboard at the main content, not the page end.
  useEffect(() => {
    if (document.activeElement === document.body) document.getElementById("main")?.focus({ preventScroll: true });
  }, [path]);
  return (
    <>
      <a className="skip-link" href="#main" onClick={(e) => { e.preventDefault(); document.getElementById("main")?.focus(); }}>
        Skip to main content
      </a>
      <header className="shell-header">
        <div className="shell-bar">
          <a className="shell-brand" href="#/"><Logo size={30} />De-identification Station</a>
          <button
            type="button"
            className="shell-menu-btn"
            aria-expanded={open}
            aria-controls="shell-nav"
            aria-label={open ? "Close menu" : "Open menu"}
            onClick={() => setOpen((v) => !v)}
          >
            <span aria-hidden="true">☰</span>
          </button>
          <nav id="shell-nav" className={open ? "shell-nav open" : "shell-nav"} aria-label="Main">
            <ul>
              {items.map((item) => (
                <li key={item.to}>
                  <a
                    href={`#${item.to}`}
                    aria-current={isCurrent(item, path, items) ? "page" : undefined}
                    onClick={() => setOpen(false)}
                  >
                    {item.label}
                  </a>
                </li>
              ))}
            </ul>
          </nav>
          <div className="shell-user">
            <span className="shell-user-name" title={me?.roles.join(", ")}>
              {me?.username} <span className="shell-roles">({me?.roles.join(", ")})</span>
            </span>
            <button type="button" className="btn btn-secondary shell-signout" onClick={() => void signOut()}>
              Sign out
            </button>
          </div>
        </div>
      </header>
      <PreApprovalBanner preapproval={status ? status.preapproval : null} text={status?.banner} />
      <main id="main" tabIndex={-1} className="page">
        {children}
      </main>
    </>
  );
}
