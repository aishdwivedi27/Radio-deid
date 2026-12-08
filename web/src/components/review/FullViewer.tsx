import { useEffect, useRef, useState } from "react";

interface Props {
  imageId: string;
  src: string;
  onClose: () => void;
  onOpenViewer?: () => Promise<string>; // opens the DICOM file in the station's viewer; resolves to a message
}

type Zoom = "fit" | 1 | 2;
const ZOOMS: { value: Zoom; label: string }[] = [{ value: "fit", label: "Fit" }, { value: 1, label: "100%" }, { value: 2, label: "200%" }];

// Full-screen check of one de-identified image at native pixels (D-070): fit / 100% / 200% with scrolling,
// brightness and contrast (display only, like window/level), Esc closes. Optionally hands the DICOM file to
// the station's own DICOM viewer.
export function FullViewer({ imageId, src, onClose, onOpenViewer }: Props) {
  const [zoom, setZoom] = useState<Zoom>("fit");
  const [brightness, setBrightness] = useState(100);
  const [contrast, setContrast] = useState(100);
  const [natural, setNatural] = useState<{ w: number; h: number } | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const closeRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    closeRef.current?.focus();
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      }
    }
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [onClose]);

  const size = zoom === "fit" || !natural ? undefined : { width: natural.w * zoom, height: natural.h * zoom };

  async function openViewer() {
    if (!onOpenViewer) return;
    setMessage("Opening…");
    setMessage(await onOpenViewer());
  }

  return (
    <div className="full-viewer" role="dialog" aria-modal="true" aria-label={`Image ${imageId} at full size`}>
      <div className="full-viewer-bar">
        <span className="mono">{imageId}</span>
        <span className="full-viewer-group" role="group" aria-label="Zoom">
          {ZOOMS.map((z) => (
            <button key={z.label} type="button" className={zoom === z.value ? "btn btn-primary" : "btn btn-secondary"}
              aria-pressed={zoom === z.value} onClick={() => setZoom(z.value)}>{z.label}</button>
          ))}
        </span>
        <label>Brightness
          <input type="range" min={20} max={300} value={brightness} onChange={(e) => setBrightness(Number(e.target.value))} />
        </label>
        <label>Contrast
          <input type="range" min={20} max={300} value={contrast} onChange={(e) => setContrast(Number(e.target.value))} />
        </label>
        <button type="button" className="btn btn-secondary" onClick={() => { setBrightness(100); setContrast(100); setZoom("fit"); }}>
          Reset
        </button>
        {onOpenViewer ? (
          <button type="button" className="btn btn-secondary" onClick={() => void openViewer()}>Open in DICOM viewer</button>
        ) : null}
        <button ref={closeRef} type="button" className="btn btn-secondary" onClick={onClose}>Close (Esc)</button>
        {message ? <span role="status" className="hint">{message}</span> : null}
      </div>
      <div className="full-viewer-stage">
        <img src={src} alt={`Image ${imageId}, full size`} className={zoom === "fit" ? "fit" : undefined}
          style={{ ...size, filter: `brightness(${brightness}%) contrast(${contrast}%)` }}
          onLoad={(e) => setNatural({ w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })} />
      </div>
    </div>
  );
}
