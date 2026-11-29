import { useState } from "react";
import type { PendingImage } from "../../api/review";

interface Props {
  images: PendingImage[];
  viewed: Set<string>;
  needFullView: boolean;
  onFullView: (imageId: string) => void;
}

// Thumbnails labelled with their image_id; click one to view it large. "Full size" loads the native-size PNG,
// which the station records as viewed (A7-I needs every masked image opened at full size, TR-REV-05).
export function ImageStrip({ images, viewed, needFullView, onFullView }: Props) {
  const [current, setCurrent] = useState(images[0]?.image_id ?? null);
  const [full, setFull] = useState<string | null>(null);
  const shown = images.find((i) => i.image_id === current) ?? null;

  function openFull(img: PendingImage) {
    setCurrent(img.image_id);
    setFull(img.image_id);
    onFullView(img.image_id);
  }

  return (
    <section aria-labelledby="images-h" className="card section">
      <h2 id="images-h">Images ({images.length})</h2>
      <ul className="image-strip">
        {images.map((img) => (
          <li key={img.image_id}>
            <button type="button" className={img.image_id === current ? "thumb current" : "thumb"}
              aria-pressed={img.image_id === current} onClick={() => setCurrent(img.image_id)}>
              <img src={img.url} alt={`Image ${img.image_id}`} loading="lazy" width={120} height={120} />
              <span className="mono image-id" data-testid="image-id">{img.image_id}</span>
            </button>
            <span className="thumb-meta">
              {img.ocr_regions ? <span className="chip chip-warn">{img.ocr_regions} masked</span> : null}
              {needFullView ? (
                viewed.has(img.image_id) ? <span className="chip chip-ok">seen full size</span>
                  : <span className="chip chip-bad">not yet opened</span>
              ) : null}
            </span>
          </li>
        ))}
      </ul>
      {shown ? (
        <figure className="image-large">
          <img src={full === shown.image_id ? shown.full_url : shown.url} alt={`Image ${shown.image_id}, large view`} />
          <figcaption>
            <span className="mono">{shown.image_id}</span>{" "}
            <button type="button" className="btn btn-secondary" onClick={() => openFull(shown)}>
              Open full size
            </button>
          </figcaption>
        </figure>
      ) : null}
    </section>
  );
}
