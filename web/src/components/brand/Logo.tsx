// Station mark: the corner brackets of an image viewer around a masked text line (the grey mask the
// pipeline draws over burned-in names, D-075). Decorative: the product name always sits beside it as text.
export function Logo({ size = 32 }: { size?: number }) {
  return (
    <svg className="logo" width={size} height={size} viewBox="0 0 48 48" aria-hidden="true" focusable="false">
      <rect width="48" height="48" rx="11" fill="var(--logo-tile, #24425f)" />
      <g fill="none" stroke="var(--logo-ink, #f1f5f9)" strokeWidth="3" strokeLinecap="round">
        <path d="M10 18v-8h8M30 10h8v8M38 30v8h-8M18 38h-8v-8" />
      </g>
      <rect x="15" y="20" width="18" height="5" rx="1.5" fill="var(--logo-mask, #8a96a6)" />
      <rect x="15" y="28" width="9" height="3" rx="1.5" fill="var(--logo-ink, #f1f5f9)" />
    </svg>
  );
}
