export default function BrandMark({ size = 26 }: { size?: number }) {
  return (
    <svg className="brand-mark" width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <circle cx="16" cy="16" r="14.5" fill="none" stroke="currentColor" strokeOpacity="0.35" />
      <circle cx="16" cy="16" r="9" fill="none" stroke="currentColor" strokeOpacity="0.18" />
      <polyline points="5,21 11,17 15,19 20,11 27,8" fill="none" stroke="#c8f05a" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" />
      <circle cx="27" cy="8" r="2.4" fill="#c8f05a" />
    </svg>
  );
}
