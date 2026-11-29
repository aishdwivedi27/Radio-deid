import type { RecordItem } from "../../api/records";
import { previewUrl } from "../../api/records";
import { formatWhen } from "../common/format";

interface Props {
  items: RecordItem[];
  categories: Record<string, string>;
  reviewers: Record<string, string>;
}

// The SPEC §5.4 columns: Preview · Record ID · Patient code · Modality/body part · Images · Report ·
// Redactions · Text masked · Finding category · Version · Finalised · Reviewer.
export function RecordsTable({ items, categories, reviewers }: Props) {
  return (
    <div className="table-wrap card">
      <table className="records">
        <caption className="visually-hidden">Finalised records, newest first</caption>
        <thead>
          <tr>
            <th scope="col">Preview</th>
            <th scope="col">Record ID</th>
            <th scope="col">Patient code</th>
            <th scope="col">Modality / body part</th>
            <th scope="col" className="num">Images</th>
            <th scope="col">Report</th>
            <th scope="col" className="num">Redactions</th>
            <th scope="col" className="num">Text masked</th>
            <th scope="col">Finding category</th>
            <th scope="col" className="num">Version</th>
            <th scope="col">Finalised</th>
            <th scope="col">Reviewer</th>
          </tr>
        </thead>
        <tbody>
          {items.map((r) => (
            <tr key={r.record_id}>
              <td>
                {r.withdrawn ? <span className="chip chip-bad">withdrawn</span>
                  : <img className="rec-thumb" src={previewUrl(r.record_id)} alt="" loading="lazy" width={48} height={48} />}
              </td>
              <td><a className="mono" href={`#/records/${r.record_id}`}>{r.record_id}</a></td>
              <td className="mono">{r.patient_code}</td>
              <td>{r.modalities.join("/")} {r.body_part}</td>
              <td className="num">{r.n_images}</td>
              <td>{r.report_present ? "Yes" : "No"}</td>
              <td className="num">{r.redactions}</td>
              <td className="num">{r.text_masked}</td>
              <td>{r.finding_category ? categories[r.finding_category] ?? r.finding_category : "—"}</td>
              <td className="num">{r.version}</td>
              <td>{formatWhen(r.finalised_at)}</td>
              <td>{r.reviewer_id ? reviewers[r.reviewer_id] ?? r.reviewer_id : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
