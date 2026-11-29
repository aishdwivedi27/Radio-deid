import { useRef, useState, type DragEvent } from "react";
import type { UploadItem } from "../../api/jobs";
import { fromDataTransfer, fromFileList } from "./collectFiles";

// Drag and drop files or whole folders (read recursively), or browse for files or a folder.
export function DropZone({ onAdd, disabled }: { onAdd: (items: UploadItem[]) => void; disabled: boolean }) {
  const [over, setOver] = useState(false);
  const files = useRef<HTMLInputElement>(null);
  const folder = useRef<HTMLInputElement>(null);

  async function drop(e: DragEvent) {
    e.preventDefault();
    setOver(false);
    if (!disabled) onAdd(await fromDataTransfer(e.dataTransfer));
  }

  function picked(input: HTMLInputElement | null) {
    if (!input) return;
    onAdd(fromFileList(input.files));
    input.value = "";
  }

  return (
    <div
      className={over ? "drop-zone over" : "drop-zone"}
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
    >
      <p>Drop DICOM files, report files or whole study folders here.</p>
      <div className="actions actions-center">
        <button type="button" className="btn btn-secondary" disabled={disabled} onClick={() => files.current?.click()}>
          Browse files
        </button>
        <button type="button" className="btn btn-secondary" disabled={disabled} onClick={() => folder.current?.click()}>
          Browse folder
        </button>
      </div>
      <input ref={files} type="file" multiple hidden aria-label="Choose files" onChange={(e) => picked(e.currentTarget)} />
      <input
        ref={folder}
        type="file"
        hidden
        aria-label="Choose a folder"
        onChange={(e) => picked(e.currentTarget)}
        {...{ webkitdirectory: "", directory: "" }}
      />
    </div>
  );
}
