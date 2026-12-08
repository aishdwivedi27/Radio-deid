import { useSession } from "../../app/session";
import { getRecord, getRecordFacets, imageUrl, type RecordDetail } from "../../api/records";
import type { PendingImage } from "../../api/review";
import { ErrorNotice, Notice } from "../../components/common/Notice";
import { StatusChip } from "../../components/common/StatusChip";
import { BadgePanel, TextPanel, VersionsTimeline } from "../../components/records/DetailPanels";
import "../../components/records/records.css";
import { WithdrawDefectPanel } from "../../components/records/WithdrawDefectPanel";
import { ImageStrip } from "../../components/review/ImageStrip";
import { openDicom, openOriginal } from "../../components/review/viewerLinks";
import "../../components/review/review.css";
import { useApi } from "../../hooks/useApi";

const NONE = new Set<string>();
const noop = () => undefined;

export function stripImages(d: RecordDetail): PendingImage[] {
  return d.images.map((i) => ({
    image_id: i.image_id, url: imageUrl(d.record_id, i.image_id), full_url: imageUrl(d.record_id, i.image_id, true),
    new: false, modality: i.modality, ocr_regions: i.ocr_regions ?? 0,
  }));
}

// Record detail (SPEC §5.4): versions, images labelled with image_id, redacted report, record.json, the image
// rows and the live consistency badge. A withdrawn record shows its rows only; its files are gone.
export function RecordDetailPage({ rid }: { rid: string }) {
  const { can } = useSession();
  const detail = useApi(() => getRecord(rid), [rid]);
  const facets = useApi(getRecordFacets);
  const back = <a href="#/records">← Records</a>;
  if (detail.error) return <>{back}<ErrorNotice error={detail.error} /></>;
  const d = detail.data;
  if (!d) return <p className="hint">Loading…</p>;
  const categories = Object.fromEntries((facets.data?.finding_categories ?? []).map((c) => [c.code, c.label]));
  const reviewers = Object.fromEntries((facets.data?.reviewers ?? []).map((r) => [r.user_id, r.username]));
  const row = d.versions.find((v) => v.version === d.finalised_version)?.row as
    { modalities?: string[]; body_part?: string } | undefined;
  return (
    <>
      <div className="page-head review-head">
        {back}
        <h1>Record <span className="mono">{d.record_id}</span></h1>
        <StatusChip status={d.state} />
        <span className="hint">
          Patient <span className="mono">{d.patient_code}</span> · {(row?.modalities ?? []).join("/")} {row?.body_part} · v{d.finalised_version}
        </span>
        <button type="button" className="btn btn-secondary" onClick={detail.reload}>Re-check</button>
      </div>
      {d.state === "withdrawn" ? <Notice tone="warn">This record was withdrawn. Its files were removed from the output folder; the rows already written stay in the append-only files.</Notice> : null}
      <div className="detail-grid">
        <div>
          {d.state !== "withdrawn" && d.images.length ? (
            <ImageStrip images={stripImages(d)} viewed={NONE} needFullView={false} onFullView={noop}
              onOpenViewer={() => openDicom(d.record_id, "records")}
              onOpenOriginal={can("pending.view_original") ? () => openOriginal(d.record_id, "records") : undefined} />
          ) : null}
          <TextPanel id="imgrows" title={`Image rows (${d.images.length})`} label="Image rows as JSON lines"
            text={d.images.map((i) => JSON.stringify(i)).join("\n") || "—"} />
          {d.record_json ? (
            <TextPanel id="recjson" title="record.json" label="record.json" text={JSON.stringify(d.record_json, null, 2)} />
          ) : null}
        </div>
        <div>
          <BadgePanel badge={d.badge} />
          <VersionsTimeline versions={d.versions} current={d.finalised_version} reviewers={reviewers} categories={categories} />
          {d.state !== "withdrawn" ? (
            <TextPanel id="report" title="Report" label="Redacted report text"
              text={d.report_text ?? "No report — this record is images only."} />
          ) : null}
          {d.state === "finalised" && can("records.withdraw") ? (
            <WithdrawDefectPanel rid={d.record_id} onDone={detail.reload} />
          ) : null}
        </div>
      </div>
    </>
  );
}
