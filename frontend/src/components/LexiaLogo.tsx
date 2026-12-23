import React from 'react';

interface LexiaLogoProps {
  /** 'header' = compact top-bar wordmark, 'card' = medium brand card, 'hero' = centered login mark */
  variant?: 'header' | 'card' | 'hero';
  showKorean?: boolean;
  className?: string;
}

/**
 * Bespoke LEXIA brand mark:
 * Architectural geometric "L" formed by an open parchment spine + refined prism spark.
 * Sits directly on the canvas (no button pill box) like a true editorial software wordmark.
 */
export const LexiaMarkSvg: React.FC<{ className?: string }> = ({ className = 'h-5 w-5' }) => (
  <svg
    viewBox="0 0 28 28"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
    className={className}
  >
    {/* Subtle open-book / parchment frame */}
    <path
      d="M5.5 5.25C5.5 4.55964 6.05964 4 6.75 4H12.5C13.8807 4 15 5.11929 15 6.5V22.75C15 21.7835 14.2165 21 13.25 21H6.75C6.05964 21 5.5 20.4404 5.5 19.75V5.25Z"
      fill="currentColor"
    />
    {/* Architectural "L" base stroke sweeping across the right page */}
    <path
      d="M15 22.75C15 21.7835 15.7835 21 16.75 21H22.25C22.9404 21 23.5 21.5596 23.5 22.25C23.5 22.9404 22.9404 23.5 22.25 23.5H15V22.75Z"
      fill="currentColor"
    />
    {/* Fine right-page hairline */}
    <path
      d="M15 6.5C15 5.11929 16.1193 4 17.5 4H21.25C21.9404 4 22.5 4.55964 22.5 5.25V17.5"
      stroke="currentColor"
      strokeWidth="1.85"
      strokeLinecap="round"
    />
    {/* Wisdom prism spark accent */}
    <path
      d="M19.2 9.2L19.85 11.15L21.8 11.8L19.85 12.45L19.2 14.4L18.55 12.45L16.6 11.8L18.55 11.15L19.2 9.2Z"
      fill="var(--lx-accent)"
    />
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
        <LexiaMarkSvg className="h-9 w-9 text-[#191919]" />
        <div className="mt-2.5 flex items-baseline gap-1.5">
          <span className="text-[20px] font-bold tracking-[0.22em] text-[#191919]">LEXIA</span>
          {showKorean && (
            <span className="text-[12.5px] font-medium tracking-normal text-[#787774]">렉시아</span>
          )}
        </div>
      </div>
    );
  }

  if (variant === 'card') {
    return (
      <div className={`inline-flex items-center gap-2 select-none ${className}`}>
        <LexiaMarkSvg className="h-5 w-5 shrink-0 text-[#191919]" />
        <span className="text-[15.5px] font-bold tracking-[0.18em] text-[#191919]">LEXIA</span>
        {showKorean && (
          <span className="text-[12.5px] font-medium text-[#787774]">렉시아</span>
        )}
      </div>
    );
  }

  // Default: ultra-clean frameless top-bar brand wordmark
  return (
    <div
      aria-label="LEXIA (렉시아)"
      className={`inline-flex shrink-0 items-center gap-1.5 px-1 select-none ${className}`}
    >
      <LexiaMarkSvg className="h-[19px] w-[19px] shrink-0 text-[#191919]" />
      <span className="hidden text-[13.5px] font-bold tracking-[0.2em] text-[#191919] md:inline">
        LEXIA
      </span>
    </div>
  );
};
