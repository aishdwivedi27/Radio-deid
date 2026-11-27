import { useEffect } from "react";
import { AppShell } from "../components/layout/AppShell";
import { Notice } from "../components/common/Notice";
import { PreApprovalBanner } from "../components/PreApprovalBanner";
import { LoginPage } from "../pages/auth/LoginPage";
import { PasswordChangePage } from "../pages/auth/PasswordChangePage";
import { ForbiddenPage, NotFoundPage } from "../pages/PlaceholderPage";
import { SetupPage } from "../pages/setup/SetupPage";
import { resolve } from "./routes";
import { useLocation } from "./router";
import { useSession } from "./session";

// Which screen to show: setup, sign-in, forced password change, or the routed screen inside the shell.
export function App() {
  const { phase, status, me, refresh } = useSession();
  const { path } = useLocation();
  const { route, params, allowed } = resolve(path, me?.permissions ?? []);

  useEffect(() => {
    document.title = route && phase === "active" ? `${route.title} · De-identification Station` : "De-identification Station";
  }, [route, phase]);

  if (phase === "loading") return <p className="page hint">Loading…</p>;
  if (phase === "down") {
    return (
      <main id="main" className="page-narrow">
        <h1>De-identification Station</h1>
        <Notice tone="bad">The local server is not responding. Start the app, then try again.</Notice>
        <button className="btn" type="button" onClick={() => void refresh()}>
          Try again
        </button>
      </main>
    );
  }
  const banner = <PreApprovalBanner preapproval={status ? status.preapproval : null} text={status?.banner} />;
  if (phase === "setup") return <>{banner}<SetupPage /></>;
  if (phase === "signed_out") return <>{banner}<LoginPage /></>;
  if (phase === "password_change") return <>{banner}<PasswordChangePage /></>;
  return (
    <AppShell path={path}>
      {!route ? <NotFoundPage /> : allowed ? route.render(params) : <ForbiddenPage />}
    </AppShell>
  );
}
