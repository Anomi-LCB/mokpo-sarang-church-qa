import React from 'react';
import { BookOpen, Landmark } from 'lucide-react';
import { LexiaMarkSvg } from './LexiaLogo';

/**
 * Editorial visual-storytelling block for the "LEXIA 정보" popup:
 *   Lexis (말씀·텍스트) + -ia (공간) = LEXIA (문서와 책에서 지혜를 길어 올리는 지능형 작업실)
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

      {/* Visual Etymology Equation Strip: Lexis + -ia = LEXIA */}
      <div className="flex items-center justify-between gap-1.5">
        <div className="flex flex-1 flex-col items-center rounded-xl border border-lx-border bg-lx-rail/60 px-2 py-2.5 text-center">
          <BookOpen className="h-[18px] w-[18px] text-lx-ink" strokeWidth={1.7} />
          <span className="mt-1.5 font-mono text-[11.5px] font-bold tracking-tight text-lx-ink">Lexis</span>
          <span className="text-[11.5px] text-lx-muted">말씀·텍스트</span>
        </div>

        <span className="shrink-0 font-mono text-[14px] font-semibold text-lx-muted" aria-hidden="true">
          +
        </span>

        <div className="flex flex-1 flex-col items-center rounded-xl border border-lx-border bg-lx-rail/60 px-2 py-2.5 text-center">
          <Landmark className="h-[18px] w-[18px] text-lx-ink" strokeWidth={1.7} />
          <span className="mt-1.5 font-mono text-[11.5px] font-bold tracking-tight text-lx-ink">-ia</span>
          <span className="text-[11.5px] text-lx-muted">공간</span>
        </div>

        <span className="shrink-0 font-mono text-[14px] font-semibold text-lx-accent" aria-hidden="true">
          =
        </span>

        <div className="flex flex-1 flex-col items-center rounded-xl border border-lx-accent-border bg-lx-accent-soft/75 px-2 py-2.5 text-center">
          <LexiaMarkSvg className="h-[18px] w-[18px] text-lx-accent" />
          <span className="mt-1.5 font-mono text-[11.5px] font-extrabold tracking-[0.06em] text-lx-accent">
            LEXIA
          </span>
          <span className="text-[11.5px] font-medium text-lx-ink-2">지혜의 공간</span>
        </div>
      </div>
    </div>
  );
};
