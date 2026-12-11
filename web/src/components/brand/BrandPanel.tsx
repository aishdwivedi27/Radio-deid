import { Logo } from "./Logo";
import "./brand.css";

// Sign-in brand panel. The film frame shows what the station does to a study: the burned-in name is masked
// grey, age and sex stay readable (D-076) and the record ID becomes the pseudonym. All values are invented.
export function BrandPanel() {
  return (
    <aside className="brand-panel" aria-label="About this station">
      <div className="brand-mark">
        <Logo size={40} />
        <span className="brand-name">
          De-identification <span>Station</span>
        </span>
      </div>

      <figure className="brand-film" aria-hidden="true">
        <div className="film-image" />
        <div className="film-corner film-tl">
          <span className="film-mask" />
          <span>58Y/M</span>
          <span>ID S3A91C07E5B2F</span>
        </div>
        <div className="film-corner film-tr">
          <span>CR · CHEST PA</span>
          <span>1 of 1</span>
        </div>
        <div className="film-corner film-bl">PSEUDONYMISED</div>
        <div className="film-corner film-br">W 4096 · L 2048</div>
      </figure>

      <div className="brand-copy">
        <p className="brand-lead">Research-ready imaging, prepared on this computer.</p>
        <ul className="brand-facts">
          <li>X-ray, CT, MRI, mammography, DEXA and ultrasound, one study at a time.</li>
          <li>A reviewer approves every record before it is written.</li>
          <li>No network connection. The centre keeps the key.</li>
        </ul>
      </div>
    </aside>
  );
}
