// Jobs screen logic: per-folder table against reconciliation.csv (T30/T33 screen part), upload file lists.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { fromFileList, merge, stripSingleRoot } from "./collectFiles";
import { parseCsv, rowsFromCsv, rowsFromSummary } from "./folderRows";
import { FolderTable } from "./FolderTable";
import { JOB_ID, NAMES, RECONCILIATION_CSV, SUMMARY } from "./fixtures";

afterEach(cleanup);

const file = (name: string, rel = "") => {
  const f = new File(["x"], name);
  if (rel) Object.defineProperty(f, "webkitRelativePath", { value: rel });
  return f;
};

describe("per-folder table (T30, T33 screen part)", () => {
  it("parses quoted CSV fields", () => {
    expect(parseCsv('a,"b, ""c""",d\r\n1,2,3\n')).toEqual([["a", 'b, "c"', "d"], ["1", "2", "3"]]);
  });

  it("gives the same rows from the live summary and from reconciliation.csv", () => {
    expect(rowsFromSummary(SUMMARY, NAMES)).toEqual(rowsFromCsv(RECONCILIATION_CSV));
  });

  it("shows exactly the counts in reconciliation.csv, with report columns and links", () => {
    render(<FolderTable jobId={JOB_ID} rows={rowsFromCsv(RECONCILIATION_CSV)} canSkips canReview />);
    const [head, ...body] = parseCsv(RECONCILIATION_CSV);
    const cols = ["studies_found", "processed", "awaiting_review", "auto_qa_failed", "skipped", "errors",
      "with_report", "without_report"];
    const rows = screen.getAllByRole("row").slice(1);
    expect(rows).toHaveLength(body.length);
    body.forEach((csv, i) => {
      const cells = within(rows[i]).getAllByRole("cell").map((c) => c.textContent);
      expect(within(rows[i]).getByRole("rowheader").textContent).toBe(csv[0]);
      expect(cells.slice(0, cols.length)).toEqual(cols.map((c) => csv[head.indexOf(c)]));
      expect(cells[cols.length]).toContain(csv[head.indexOf("balanced")] === "yes" ? "balanced" : "not balanced");
    });
    const hrefs = within(rows[1]).getAllByRole("link").map((a) => a.getAttribute("href"));
    expect(hrefs).toEqual(["#/review", `#/jobs/${JOB_ID}/skips`]);
  });

  it("does not link counts the role cannot open", () => {
    render(<FolderTable jobId={JOB_ID} rows={rowsFromCsv(RECONCILIATION_CSV)} canSkips={false} canReview={false} />);
    expect(screen.queryAllByRole("link")).toHaveLength(0);
  });
});

describe("upload file lists", () => {
  it("keeps relative folder paths from Browse folder", () => {
    const items = fromFileList([file("a.dcm", "inbox/CT1/a.dcm"), file("r.txt")]);
    expect(items.map((i) => i.path)).toEqual(["inbox/CT1/a.dcm", "r.txt"]);
  });

  it("treats one dropped folder like a folder job on it", () => {
    const one = fromFileList([file("a", "inbox/CT1/a"), file("b", "inbox/US1/b")]);
    expect(stripSingleRoot(one).map((i) => i.path)).toEqual(["CT1/a", "US1/b"]);
    const two = fromFileList([file("a", "CT1/a"), file("b", "US1/b")]);
    expect(stripSingleRoot(two).map((i) => i.path)).toEqual(["CT1/a", "US1/b"]);
  });

  it("does not add the same path twice", () => {
    const a = fromFileList([file("a", "CT1/a")]);
    expect(merge(a, fromFileList([file("a", "CT1/a"), file("b", "CT1/b")]))).toHaveLength(2);
  });
});
