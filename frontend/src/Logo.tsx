// OpsAgent işareti: altı delikli işlem fişi + onay (ajan hazırlar, insan onaylar). Renk metinden (currentColor).
export function LogoMark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" fill="none" aria-hidden className={className}>
      <path d="M6.5 5.5c0-.55.45-1 1-1h17c.55 0 1 .45 1 1v20.75c-1.25 1.35-2.55 1.35-3.8 0-1.25 1.35-2.55 1.35-3.8 0-1.25 1.35-2.55 1.35-3.8 0-1.25 1.35-2.55 1.35-3.8 0-1.25 1.35-2.55 1.35-3.8 0V5.5Z" stroke="currentColor" strokeWidth="2.25" strokeLinejoin="round" />
      <path d="M11.25 15.75 14.5 19l6.5-6.75" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}
