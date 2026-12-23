import React from 'react';

interface LexiaLogoProps {
  /** 'header' = compact top-bar wordmark, 'card' = medium brand card, 'hero' = centered login mark */
  variant?: 'header' | 'card' | 'hero';
  showKorean?: boolean;
  className?: string;
}

/**
 * Bespoke LEXIA "L-Folio" architectural codex monogram (24x24 optical grid):
 * Monolithic lectern/L frame with Oxford Prussian rubrication bookmark bars.
 * Zero generic AI sparkle clichés — timeless scholarly & legal gravitas.
 */
export const LexiaMarkSvg: React.FC<{ className?: string }> = ({ className = 'h-[18px] w-[18px]' }) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
    className={className}
  >
    {/* Outer architectural folio frame */}
    <path
      d="M4.5 3.5H13.5V5.5H6.5V18.5H19.5V15H21.5V19.25C21.5 19.94 20.94 20.5 20.25 20.5H5.75C5.06 20.5 4.5 19.94 4.5 19.25V3.5Z"
      fill="currentColor"
    />
    {/* Inner 'L' lectern pillar */}
    <path d="M9.5 8H11.5V14.5H16.5V16.5H9.5V8Z" fill="currentColor" />
    {/* Editorial rubrication / bookmark bars */}
    <rect x="16" y="3.5" width="5.5" height="2.25" rx="0.75" fill="var(--lx-accent)" />
    <rect x="16" y="7.75" width="3.5" height="2" rx="0.65" fill="var(--lx-accent)" fillOpacity="0.45" />
  </svg>
);

export const LexiaLogo: React.FC<LexiaLogoProps> = ({
  variant = 'header',
  showKorean = false,
  className = '',
}) => {
  if (variant === 'hero') {
    return (
      <div className={`inline-flex flex-col items-center select-none ${className}`}>
        <div className="flex h-[54px] w-[54px] items-center justify-center rounded-2xl border border-lx-border bg-lx-rail shadow-[var(--lx-shadow-xs)]">
          <LexiaMarkSvg className="h-8 w-8 text-lx-ink" />
        </div>
        <div className="mt-3 flex flex-col items-center gap-1">
          <span className="text-[21px] font-semibold tracking-[0.24em] text-lx-ink">LEXIA</span>
          {showKorean && (
            <span className="font-serif text-[12.5px] font-medium tracking-normal text-lx-muted">
              렉시아 · 지능형 문서 작업실
            </span>
          )}
        </div>
      </div>
    );
  }

  if (variant === 'card') {
    return (
      <div className={`inline-flex items-center gap-2 select-none ${className}`}>
        <LexiaMarkSvg className="h-5 w-5 shrink-0 text-lx-ink" />
        <span className="text-[15px] font-semibold tracking-[0.18em] text-lx-ink">LEXIA</span>
        {showKorean && (
          <>
            <span className="h-3 w-px bg-lx-border-strong" aria-hidden="true" />
            <span className="font-serif text-[12.5px] font-medium text-lx-muted">렉시아</span>
          </>
        )}
      </div>
    );
  }

  // Default: calm frameless top-bar architectural wordmark
  return (
    <div
      aria-label="LEXIA (렉시아)"
      className={`inline-flex shrink-0 items-center gap-2 px-0.5 select-none ${className}`}
    >
      <LexiaMarkSvg className="h-[18px] w-[18px] shrink-0 text-lx-ink" />
      <span className="hidden text-[13px] font-semibold tracking-[0.20em] text-lx-ink sm:inline">
        LEXIA
      </span>
    </div>
  );
};
