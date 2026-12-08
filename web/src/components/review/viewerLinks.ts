// Open the local OHIF viewer in a new tab (D-071) or its local-file page to compare with the original
// (D-072). The tab is opened before the request so the browser does not block it as a pop-up; each function
// resolves to a message to show next to the button.
import { ApiError } from "../../api/http";
import { recordOriginalLink, recordViewerLink } from "../../api/records";
import { originalLink, viewerLink } from "../../api/review";

// pending: the review screen (pending files); records: an approved record (its output files, D-073).
type Scope = "pending" | "records";

async function inNewTab<T extends { url: string }>(link: () => Promise<T>, done: (body: T) => string): Promise<string> {
  const tab = window.open("", "_blank");
  try {
    const body = await link();
    if (!tab) return "Allow pop-ups for this page to open the DICOM viewer.";
    tab.opener = null;
    tab.location.href = body.url;
    return done(body);
  } catch (e) {
    tab?.close();
    return e instanceof ApiError ? e.message : "Could not open the DICOM viewer.";
  }
}

export const openDicom = (rid: string, scope: Scope = "pending") =>
  inNewTab(() => (scope === "records" ? recordViewerLink(rid) : viewerLink(rid)), () => "Opened in the DICOM viewer (new tab).");

export const openOriginal = (rid: string, scope: Scope = "pending") =>
  inNewTab(() => (scope === "records" ? recordOriginalLink(rid) : originalLink(rid)), (b) =>
    b.folder
      ? `In the new tab click "Load folders" (or "Load files") and choose the original from: ${b.folder}`
      : 'This study was uploaded. In the new tab click "Load files" and choose the original files you uploaded.');
