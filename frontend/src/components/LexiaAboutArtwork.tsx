import React from 'react';
import { LexiaMarkSvg } from './LexiaLogo';

/** Inner 'L' pillar + editorial text bars extracted from LexiaMarkSvg (Lexis · 말씀·텍스트). */
const LexisPartSvg: React.FC<{ className?: string }> = ({ className = 'h-[22px] w-[22px]' }) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
    className={className}
  >
    <path d="M5.5 6.5H8V15H14V17.5H5.5V6.5Z" fill="currentColor" />
    <rect x="13" y="6.5" width="5.5" height="2.4" rx="0.75" fill="var(--lx-accent)" />
    <rect x="13" y="10.9" width="3.5" height="2.1" rx="0.65" fill="var(--lx-accent)" fillOpacity="0.45" />
  </svg>
);

/** Outer square architectural space frame extracted verbatim from LexiaMarkSvg (-ia · 공간). */
const IaSpacePartSvg: React.FC<{ className?: string }> = ({ className = 'h-[22px] w-[22px]' }) => (
  <svg
    viewBox="0 0 24 24"
    fill="none"
    xmlns="http://www.w3.org/2000/svg"
    aria-hidden="true"
    className={className}
  >
    <path
      d="M4.5 3.5H13.5V5.5H6.5V18.5H19.5V15H21.5V19.25C21.5 19.94 20.94 20.5 20.25 20.5H5.75C5.06 20.5 4.5 19.94 4.5 19.25V3.5Z"
      fill="currentColor"
    />
  </svg>
);

/**
 * Editorial visual-storytelling block for the "LEXIA 정보" popup:
 *   Lexis (L · 말씀·텍스트) + -ia (네모 공간) = LEXIA (완성 로고 · 지혜의 공간)
 */
export const LexiaAboutArtwork: React.FC = () => {
  return (
    <div className="space-y-3">
      {/* Museum-Grade Editorial Hero Illustration */}
      <div className="relative overflow-hidden rounded-xl border border-lx-border bg-lx-rail shadow-[var(--lx-shadow-xs)]">
        <img
          src="/lexia-about-hero.jpg"
          alt="펼쳐진 책(Lexis)과 고요한 아치형 도서관 공간(-ia)에서 금빛 지혜의 빛이 피어오르는 LEXIA 일러스트"
          width={960}
          height={540}
          className="block aspect-[16/9] w-full object-cover"
        />
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-gradient-to-t from-black/18 to-transparent"
        />
      </div>

      {/* Visual Etymology Equation Strip: L/텍스트 + 네모 공간 = LEXIA 로고 */}
      <div className="flex items-center justify-between gap-1.5">
        <div className="flex flex-1 flex-col items-center rounded-xl border border-lx-border bg-lx-rail/60 px-2 py-2.5 text-center">
          <LexisPartSvg className="h-[22px] w-[22px] text-lx-ink" />
          <span className="mt-1.5 font-mono text-[11.5px] font-bold tracking-tight text-lx-ink">Lexis</span>
          <span className="text-[11.5px] text-lx-muted">말씀·텍스트</span>
        </div>

        <span className="shrink-0 font-mono text-[14px] font-semibold text-lx-muted" aria-hidden="true">
          +
        </span>

        <div className="flex flex-1 flex-col items-center rounded-xl border border-lx-border bg-lx-rail/60 px-2 py-2.5 text-center">
          <IaSpacePartSvg className="h-[22px] w-[22px] text-lx-ink" />
          <span className="mt-1.5 font-mono text-[11.5px] font-bold tracking-tight text-lx-ink">-ia</span>
          <span className="text-[11.5px] text-lx-muted">공간</span>
        </div>

        <span className="shrink-0 font-mono text-[14px] font-semibold text-lx-accent" aria-hidden="true">
          =
        </span>

        <div className="flex flex-1 flex-col items-center rounded-xl border border-lx-accent-border bg-lx-accent-soft/75 px-2 py-2.5 text-center">
          <LexiaMarkSvg className="h-[22px] w-[22px] text-lx-ink" />
          <span className="mt-1.5 font-mono text-[11.5px] font-extrabold tracking-[0.06em] text-lx-accent">
            LEXIA
          </span>
          <span className="text-[11.5px] font-medium text-lx-ink-2">지혜의 공간</span>
        </div>
      </div>
    </div>
  );
};
