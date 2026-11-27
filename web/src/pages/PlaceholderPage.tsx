// Screens built in later Phase 6 increments show this until they land.
export function PlaceholderPage({ title }: { title: string }) {
  return (
    <>
      <h1>{title}</h1>
      <p className="hint">This screen is not built yet.</p>
    </>
  );
}

export function NotFoundPage() {
  return (
    <>
      <h1>Page not found</h1>
      <p>
        <a href="#/">Back to the dashboard</a>
      </p>
    </>
  );
}

export function ForbiddenPage() {
  return (
    <>
      <h1>Not available for your role</h1>
      <p>Your role cannot open this screen. Ask an Admin if you think this is wrong.</p>
      <p>
        <a href="#/">Back to the dashboard</a>
      </p>
    </>
  );
}
