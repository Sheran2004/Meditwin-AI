/** MediTwin mark: two overlapping rings (the "twin"), drawn as one shape so it stays crisp at any size. */
export function LogoMark({ size = 28, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" className={className} aria-hidden="true">
      <circle cx="12.5" cy="16" r="9" stroke="currentColor" strokeWidth="2.4" />
      <circle cx="19.5" cy="16" r="9" stroke="rgb(var(--signal))" strokeWidth="2.4" />
    </svg>
  );
}

export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 ${className ?? ""}`}>
      <LogoMark />
      <span className="text-[17px] font-semibold tracking-tight">MediTwin</span>
    </span>
  );
}
