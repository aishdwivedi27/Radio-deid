// Files for an upload job from a drop (DataTransfer entries, folders read recursively) or a file input
// (Browse files / Browse folder with webkitdirectory). Paths are relative and use "/".
import type { UploadItem } from "../../api/jobs";

const clean = (p: string) => p.replace(/\\/g, "/").replace(/^\/+/, "");

function readAll(reader: FileSystemDirectoryReader): Promise<FileSystemEntry[]> {
  // readEntries returns at most ~100 entries per call; keep calling until it returns none.
  return new Promise((resolve, reject) => {
    const out: FileSystemEntry[] = [];
    const next = () =>
      reader.readEntries((batch) => {
        if (!batch.length) return resolve(out);
        out.push(...batch);
        next();
      }, reject);
    next();
  });
}

async function walk(entry: FileSystemEntry, out: UploadItem[]): Promise<void> {
  if (entry.isFile) {
    const file = await new Promise<File>((resolve, reject) => (entry as FileSystemFileEntry).file(resolve, reject));
    out.push({ path: clean(entry.fullPath || file.name), file });
  } else if (entry.isDirectory) {
    for (const child of await readAll((entry as FileSystemDirectoryEntry).createReader())) await walk(child, out);
  }
}

export async function fromDataTransfer(dt: DataTransfer): Promise<UploadItem[]> {
  const entries = Array.from(dt.items ?? [])
    .map((item) => (item.kind === "file" && item.webkitGetAsEntry ? item.webkitGetAsEntry() : null))
    .filter((e): e is FileSystemEntry => e !== null);
  if (!entries.length) return fromFileList(dt.files);
  const out: UploadItem[] = [];
  for (const entry of entries) await walk(entry, out);
  return out;
}

export function fromFileList(files: FileList | File[] | null): UploadItem[] {
  return Array.from(files ?? []).map((file) => ({ path: clean(file.webkitRelativePath || file.name), file }));
}

// One dropped or browsed folder (every path starts with the same folder) is treated like a folder job on that
// folder: its subfolders become the top-level folders of the per-folder table (SPEC §6.4).
export function stripSingleRoot(items: UploadItem[]): UploadItem[] {
  const first = items[0]?.path.split("/")[0];
  if (!first || !items.every((i) => i.path.startsWith(`${first}/`))) return items;
  return items.map((i) => ({ ...i, path: i.path.slice(first.length + 1) }));
}

export function merge(current: UploadItem[], added: UploadItem[]): UploadItem[] {
  const seen = new Set(current.map((i) => i.path));
  return [...current, ...added.filter((i) => !seen.has(i.path))];
}

export const totalBytes = (items: UploadItem[]) => items.reduce((n, i) => n + i.file.size, 0);

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  const units = ["KB", "MB", "GB"];
  let v = n / 1024;
  let u = 0;
  while (v >= 1024 && u < units.length - 1) {
    v /= 1024;
    u += 1;
  }
  return `${v.toFixed(v < 10 ? 1 : 0)} ${units[u]}`;
}
