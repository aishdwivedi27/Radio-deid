import { SettingsSection } from "../../components/admin/SettingsSection";
import { UsersSection } from "../../components/admin/UsersSection";
import { SectionNav } from "../../components/common/SectionNav";
import "../../components/admin/admin.css";

const SECTIONS = [
  { id: "users", label: "Users" },
  { id: "settings", label: "Technical settings" },
];

// Admin (SPEC §2): users and technical settings. Custodian matters live on the Governance screen.
export function AdminPage({ section }: { section?: string }) {
  const current = SECTIONS.some((s) => s.id === section) ? (section as string) : "users";
  return (
    <>
      <div className="page-head"><h1>Admin</h1></div>
      <SectionNav base="/admin" sections={SECTIONS} current={current} label="Admin sections" />
      {current === "users" ? <UsersSection /> : <SettingsSection />}
    </>
  );
}
