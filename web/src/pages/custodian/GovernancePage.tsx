import type { ReactNode } from "react";
import { useSession } from "../../app/session";
import "../../components/admin/admin.css";
import { SectionNav } from "../../components/common/SectionNav";
import { BreachesSection } from "../../components/governance/BreachesSection";
import { EthicsSection } from "../../components/governance/EthicsSection";
import { KeySection } from "../../components/governance/KeySection";
import { LicenseesSection } from "../../components/governance/LicenseesSection";
import { ListsSection } from "../../components/governance/ListsSection";
import { ReidSection } from "../../components/governance/ReidSection";

const SECTIONS: { id: string; label: string; perm: string; render: () => ReactNode }[] = [
  { id: "ethics", label: "Ethics", perm: "ethics.configure", render: () => <EthicsSection /> },
  { id: "lists", label: "Patient lists", perm: "lists.import", render: () => <ListsSection /> },
  { id: "licensees", label: "Licensees", perm: "licensees.manage", render: () => <LicenseesSection /> },
  { id: "reid", label: "Re-identification tests", perm: "reid.record", render: () => <ReidSection /> },
  { id: "breaches", label: "Breach log", perm: "breaches.manage", render: () => <BreachesSection /> },
  { id: "key", label: "Key", perm: "key.manage", render: () => <KeySection /> },
];

// Governance (SPEC §4, §13): Custodian sections, plus the breach log, which the Admin shares. Each section is
// shown only to a role that holds its permission; the station checks every call again.
export function GovernancePage({ section }: { section?: string }) {
  const { can } = useSession();
  const mine = SECTIONS.filter((s) => can(s.perm));
  const current = mine.find((s) => s.id === section) ?? mine[0];
  return (
    <>
      <div className="page-head"><h1>Governance</h1></div>
      <SectionNav base="/custodian" sections={mine} current={current?.id ?? ""} label="Governance sections" />
      {current ? current.render() : <p className="hint">Nothing here for your role.</p>}
    </>
  );
}
