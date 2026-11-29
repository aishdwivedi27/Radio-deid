import "../../components/jobs/jobs.css";
import { FolderPanel } from "./FolderPanel";
import { UploadPanel } from "./UploadPanel";

// New job (Operator, Admin): upload files and folders, or run on a folder inside an approved input root.
export function NewJobPage() {
  return (
    <>
      <div className="page-head">
        <h1>New job</h1>
      </div>
      <p className="hint">
        One study is one record. Reports are matched to studies by ID only; a study without a matching report is
        processed as images only.
      </p>
      <UploadPanel />
      <FolderPanel />
    </>
  );
}
