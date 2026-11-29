// Sub-navigation between the sections of one screen (Admin, Governance), as links so Back works.
export interface Section {
  id: string;
  label: string;
}

export function SectionNav({ base, sections, current, label }: { base: string; sections: Section[]; current: string; label: string }) {
  return (
    <nav className="section-nav" aria-label={label}>
      {sections.map((s) => (
        <a key={s.id} href={`#${base}/${s.id}`} aria-current={s.id === current ? "page" : undefined}>{s.label}</a>
      ))}
    </nav>
  );
}
